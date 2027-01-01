"use client";
import { useCallback, useEffect, useRef } from "react";
import { expireCachedMessages } from "@/features/messages/hooks/useMessageExpiration";
import { api } from "@/lib/api";
import { socketUrl } from "@/lib/env";
import { useAuthStore } from "@/store/useAuthStore";
import { useChatStore } from "@/store/useChatStore";
import type { Conversation, Message, MessageReaction } from "@/types";

type ChatEvent =
  | {
      type: "error";
      message: string;
      conversation_id?: string;
      client_temp_id?: string;
    }
  | {
      type: "message:reaction_updated";
      conversation_id: string;
      message_id: string;
      reactions: MessageReaction[];
    }
  | {
      type: "conversation:timer_updated";
      conversation_id: string;
      disappearing_timer_seconds: number | null;
    }
  | { type: "messages:expired"; conversation_id: string; message_ids: string[] }
  | {
      type: "group:updated";
      conversation: Omit<Conversation, "unread_count">;
      added_user_ids?: string[];
    }
  | {
      type: "group:removed";
      conversation_id: string;
      updated_at: string;
      name: string;
    }
  | { type: "message:new"; message: Message }
  | { type: "receipt:update"; message_id: string; status: Message["status"] }
  | {
      type: "typing:start" | "typing:stop";
      conversation_id: string;
      user_id: string;
    }
  | {
      type: "presence:update";
      user_id: string;
      is_online: boolean;
      last_seen: string | null;
    };
export function useWebSocket() {
  const user = useAuthStore((s) =>
    s.user?.requires_pin_setup ? null : s.user,
  );
  const socket = useRef<WebSocket | null>(null);
  useEffect(() => {
    if (!user) return;
    let disposed = false,
      retry = 0,
      timer: ReturnType<typeof setTimeout> | undefined;
    const typingTimers = new Map<string, ReturnType<typeof setTimeout>>();
    const reconnect = () => {
      if (disposed || !useAuthStore.getState().user) return;
      useChatStore.getState().setConnection("reconnecting");
      timer = setTimeout(connect, Math.min(30000, 1000 * 2 ** retry++));
    };
    const connect = async () => {
      if (disposed) return;
      let ticket: string;
      try {
        ticket = (await api.ticket()).ticket;
      } catch {
        reconnect();
        return;
      }
      if (disposed || useAuthStore.getState().user?.id !== user.id) return;

      const url = socketUrl(window.location.origin);

      const ws = new WebSocket(url, ["signal", `ticket.${ticket}`]);
      socket.current = ws;
      ws.onopen = () => {
        if (disposed) return;
        retry = 0;
        useChatStore.getState().setConnection("connected");
      };
      ws.onmessage = (e) => {
        if (disposed || socket.current !== ws) return;
        let payload: Record<string, unknown> & { type: string };
        try {
          payload = JSON.parse(e.data);
        } catch {
          return;
        }
        if (!payload || typeof payload.type !== "string") return;
        const data = payload as unknown as ChatEvent;
        const state = useChatStore.getState();
        if (data.type === "error") {
          state.setToast(data.message);
          if (data.client_temp_id && data.conversation_id)
            state.removeMessage(data.conversation_id, data.client_temp_id);
        }
        if (data.type === "message:reaction_updated") {
          state.updateReactions(
            data.conversation_id,
            data.message_id,
            data.reactions,
          );
          return;
        }
        if (data.type === "conversation:timer_updated") {
          state.setDisappearingTimer(
            data.conversation_id,
            data.disappearing_timer_seconds,
          );
          return;
        }
        if (data.type === "messages:expired") {
          const id = data.conversation_id;
          expireCachedMessages(id, data.message_ids);
          const before = useChatStore
            .getState()
            .conversations.find((chat) => chat.id === id);
          if (before)
            void api
              .conversations()
              .then((chats) => {
                if (disposed) return;
                const fresh = chats.find((chat) => chat.id === id);
                const latest = useChatStore.getState();
                if (
                  fresh &&
                  latest.conversations.find((chat) => chat.id === id) === before
                )
                  latest.updateConversation({
                    ...before,
                    last_message: fresh.last_message,
                    unread_count:
                      latest.activeId === id ? 0 : fresh.unread_count,
                  });
              })
              .catch(() => {});
          return;
        }
        if (data.type === "group:updated" && data.conversation) {
          const chat = data.conversation;
          const isNew = !state.conversations.some(
            (item) => item.id === chat.id,
          );
          state.syncGroup(chat);
          const applied = useChatStore.getState().groupChanges[chat.id];
          if (
            isNew &&
            applied?.updatedAt === chat.updated_at &&
            !applied.removed &&
            data.added_user_ids?.includes(user.id)
          ) {
            state.setToast(`You were added to ${chat.name}`);
          }
          return;
        }
        if (data.type === "group:removed") {
          state.removeGroup(data.conversation_id, data.updated_at);
          const applied =
            useChatStore.getState().groupChanges[data.conversation_id];
          if (applied?.removed && applied.updatedAt === data.updated_at) {
            for (const [key, timer] of typingTimers) {
              if (key.startsWith(data.conversation_id + ":")) {
                clearTimeout(timer);
                typingTimers.delete(key);
              }
            }
            state.setToast(`You were removed from ${data.name}`);
          }
          return;
        }
        if (data.type === "message:new") {
          const msg = data.message;
          if (state.groupChanges[msg.conversation_id]?.removed) return;
          state.addMessage(msg);
          if (!state.conversations.some((c) => c.id === msg.conversation_id)) {
            api
              .conversations()
              .then((cs) => {
                if (!disposed)
                  state.setConversations(cs, state.groupChanges);
              })
              .catch(() => {
                if (!disposed) state.setToast("Could not sync chats");
              });
          }
          if (msg.sender_id !== user.id) {
            if (state.activeId === msg.conversation_id) {
              ws.send(
                JSON.stringify({
                  type: "message:read",
                  conversation_id: msg.conversation_id,
                }),
              );
            } else if (msg.message_type !== "system")
              state.setToast("New message in another chat");
          }
        }
        if (data.type === "receipt:update")
          state.updateReceipt(data.message_id, data.status);
        if (data.type === "typing:start" || data.type === "typing:stop") {
          if (state.groupChanges[data.conversation_id]?.removed) return;
          state.setTyping(
            data.conversation_id,
            data.user_id,
            data.type === "typing:start",
          );
          const key = data.conversation_id + ":" + data.user_id;
          clearTimeout(typingTimers.get(key));
          typingTimers.delete(key);
          if (data.type === "typing:start")
            typingTimers.set(
              key,
              setTimeout(() => {
                typingTimers.delete(key);
                if (!disposed)
                  state.setTyping(data.conversation_id, data.user_id, false);
              }, 3000),
            );
        }
        if (data.type === "presence:update")
          state.setPresence(data.user_id, {
            is_online: data.is_online,
            last_seen: data.last_seen,
          });
      };
      ws.onclose = (e) => {
        if (disposed) return;
        socket.current = null;
        if (e.code === 4401) {
          // A local logout may have closed the socket before its HTTP response arrived.
          if (!useAuthStore.getState().signingOut)
            useAuthStore.getState().clear(true);
          return;
        }
        reconnect();
      };
    };
    connect();
    return () => {
      disposed = true;
      clearTimeout(timer);
      typingTimers.forEach((t) => clearTimeout(t));
      socket.current?.close();
      socket.current = null;
    };
  }, [user?.id]);
  return useCallback((event: Record<string, unknown>) => {
    if (socket.current?.readyState === WebSocket.OPEN) {
      socket.current.send(JSON.stringify(event));
      return true;
    }
    useChatStore.getState().setToast("Reconnecting. Please try again.");
    return false;
  }, []);
}
