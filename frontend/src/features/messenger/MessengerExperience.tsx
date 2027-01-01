"use client";
import { useEffect, useState } from "react";
import { MessageCircle } from "lucide-react";
import { api, hydrate } from "@/lib/api";
import { useAuthStore, storageKey, savedSession } from "@/store/useAuthStore";
import { useChatStore } from "@/store/useChatStore";
import { useWebSocket } from "@/lib/realtime/useWebSocket";
import type { Conversation, Message } from "@/types";
import { CreatePINScreen } from "@/features/auth/components/CreatePINScreen";
import { AuthScreen } from "@/features/auth/components/AuthScreen";
import { NavRail } from "@/features/messenger/components/NavRail";
import { ConversationList } from "@/features/conversations/components/ConversationList";
import { ChatHeader } from "@/features/conversations/components/ChatHeader";
import { MessageList } from "@/features/messages/components/MessageList";
import { MessageComposer } from "@/features/messages/components/MessageComposer";
import { AddContactModal } from "@/features/conversations/components/AddContactModal";
import { CreateGroupModal } from "@/features/conversations/components/CreateGroupModal";
import { SettingsModal } from "@/features/settings/components/SettingsModal";
import { GroupInfoDrawer } from "@/features/conversations/components/GroupInfoDrawer";

import { ToastContainer } from "@/components/ui/ToastContainer";
import { KeyboardShortcutsModal } from "@/features/settings/components/KeyboardShortcutsModal";
import { useKeyboardShortcuts } from "@/features/settings/hooks/useKeyboardShortcuts";
export default function Home() {
  const account = useAuthStore((s) => s.user);
  const user = account?.requires_pin_setup ? null : account,
    setUser = useAuthStore((s) => s.setUser),
    chats = useChatStore((s) => s.conversations),
    activeId = useChatStore((s) => s.activeId),
    messages = useChatStore((s) => s.messages),
    typing = useChatStore((s) => s.typing),
    connection = useChatStore((s) => s.connection);
  const [loading, setLoading] = useState(true),
    [modal, setModal] = useState<"add" | "group" | "settings" | null>(null),
    [info, setInfo] = useState(false),
    [search, setSearch] = useState(false),
    [searchText, setSearchText] = useState(""),
    [sidebarQuery, setSidebarQuery] = useState(""),
    [shortcuts, setShortcuts] = useState(false),
    [dragging, setDragging] = useState(false);
  const sendEvent = useWebSocket(),
    state = useChatStore.getState(),
    active = chats.find((c) => c.id === activeId);
  useEffect(() => {
    document.documentElement.classList.toggle(
      "dark",
      localStorage.getItem("signal-theme") === "dark",
    );
  }, []);
  useEffect(() => {
    let disposed = false;
    const clear = () => {
      setUser(null);
      useChatStore.setState(useChatStore.getInitialState());
      setModal(null);
      setInfo(false);
      setSearch(false);
      setSearchText("");
      setSidebarQuery("");
      setShortcuts(false);
    };
    const sync = (event: StorageEvent) => {
      if (
        event.key === storageKey &&
        savedSession()?.id !== useAuthStore.getState().session
      )
        window.location.reload();
    };
    window.addEventListener("auth-cleared", clear);
    window.addEventListener("storage", sync);
    hydrate()
      .catch(() => {})
      .finally(() => {
        if (!disposed) setLoading(false);
      });
    return () => {
      disposed = true;
      window.removeEventListener("auth-cleared", clear);
      window.removeEventListener("storage", sync);
    };
  }, [setUser]);
  useEffect(() => {
    if (!user || connection !== "connected") return;
    let disposed = false;
    api
      .conversations()
      .then((cs) => {
        if (disposed) return;
        state.setConversations(cs, state.groupChanges);
        if (
          !useChatStore.getState().activeId &&
          window.matchMedia("(min-width: 768px)").matches
        )
          state.setActive(useChatStore.getState().conversations[0]?.id ?? null);
      })
      .catch(() => state.setToast("Could not load conversations"));
    return () => {
      disposed = true;
    };
  }, [user?.id, connection]);
  useEffect(() => {
    if (!activeId || !user || connection !== "connected") return;
    let disposed = false;
    api
      .messages(activeId)
      .then(async (list) => {
        if (disposed) return;
        state.setMessages(activeId, list);
        await api.read(activeId);
        if (!disposed)
          useChatStore.setState((s) => ({
            conversations: s.conversations.map((c) =>
              c.id === activeId ? { ...c, unread_count: 0 } : c,
            ),
          }));
      })
      .catch(() => {
        if (!disposed) state.setToast("Could not sync messages");
      });
    return () => {
      disposed = true;
    };
  }, [activeId, user?.id, connection]);
  const logout = async () => {
    const session = useAuthStore.getState().session;
    useAuthStore.setState({ signingOut: true });
    try {
      await api.logout();
      if (useAuthStore.getState().session === session)
        useAuthStore.getState().clear();
    } catch {
      useAuthStore.setState({ signingOut: false });
      if (useAuthStore.getState().session === session)
        state.setToast("Logout failed. Try again.");
    }
  };
  const openChat = (chat: Conversation) => {
    if (!user || useAuthStore.getState().user?.id !== user.id) return;
    state.updateConversation(chat);
    select(chat.id);
  };
  const select = (id: string | null) => {
    state.setActive(id);
    setSearchText("");
    setInfo(false);
    setSearch(false);
  };
  useKeyboardShortcuts(!!user && !loading, {
    search: () => {
      if (!window.matchMedia("(min-width: 768px)").matches) select(null);
      requestAnimationFrame(() =>
        document
          .querySelector<HTMLInputElement>("[data-sidebar-search]")
          ?.focus(),
      );
    },
    navigate: (offset) => {
      if (!chats.length) return;
      const index = chats.findIndex((chat) => chat.id === activeId);
      const next =
        index < 0 ? 0 : (index + offset + chats.length) % chats.length;
      select(chats[next].id);
    },
    escape: () => {
      if (useChatStore.getState().replyingToMessage) state.setReply(null);
      else if (info) setInfo(false);
      else if (search || searchText) {
        setSearch(false);
        setSearchText("");
      } else if (sidebarQuery) setSidebarQuery("");
      else return false;
      return true;
    },
    newChat: () => setModal("add"),
    newGroup: () => setModal("group"),
    help: () => setShortcuts((show) => !show),
  });
  const sendMedia = async (
    file: File,
    type: "image" | "file",
    caption: string,
  ) => {
    if (!active || !user) return false;
    const reply = useChatStore.getState().replyingToMessage;
    const id = crypto.randomUUID();
    const localUrl = URL.createObjectURL(file);
    const optimistic: Message = {
      id,
      conversation_id: active.id,
      sender_id: user.id,
      content: caption,
      message_type: type,
      attachments: [
        {
          id: `temp-${id}`,
          url: localUrl,
          original_filename: file.name,
          mime_type: file.type || "application/octet-stream",
          attachment_type: type,
          size_bytes: file.size,
        },
      ],
      client_temp_id: id,
      created_at: new Date().toISOString(),
      status: "sending",
      reply_to: reply,
    };
    state.addMessage(optimistic);
    try {
      const result = await api.upload(
        active.id,
        file,
        type,
        caption,
        id,
        reply?.id,
      );
      state.addMessage(result);
      if (useChatStore.getState().replyingToMessage === reply)
        state.setReply(null);
      return true;
    } catch (e) {
      state.removeMessage(active.id, id);
      state.setToast((e as Error).message);
      return false;
    } finally {
      URL.revokeObjectURL(localUrl);
    }
  };
  const send = async (content: string) => {
    if (!active || !user) return false;
    const reply = useChatStore.getState().replyingToMessage;
    const temp = crypto.randomUUID();
    const optimistic: Message = {
      id: temp,
      conversation_id: active.id,
      sender_id: user.id,
      content,
      message_type: "text",
      client_temp_id: temp,
      attachments: [],
      created_at: new Date().toISOString(),
      status: "sending",
      reply_to: reply,
    };
    if (
      !sendEvent({
        type: "message:send",
        conversation_id: active.id,
        content,
        client_temp_id: temp,
        reply_to_message_id: reply?.id,
      })
    )
      return false;
    state.addMessage(optimistic);
    state.setReply(null);
    setTimeout(() => {
      const store = useChatStore.getState();
      if (
        store.messages[active.id]?.some(
          (m) => m.id === temp && m.status === "sending",
        )
      ) {
        store.updateReceipt(temp, "unconfirmed");
        store.setToast("Send unconfirmed. Check the chat before resending.");
      }
    }, 15000);
    return true;
  };
  if (loading)
    return (
      <div className="grid h-screen place-items-center bg-[#f6f6f6]">
        <div className="h-12 w-12 animate-pulse rounded-full bg-[#2C6BED]" />
      </div>
    );
  if (account?.requires_pin_setup && !account.has_pin)
    return <CreatePINScreen user={account} />;
  if (!user) return <AuthScreen />;
  return (
    <main className="flex h-dvh overflow-hidden text-[#1b1b1b]">
      <div
        className={`${active ? "hidden" : "flex"} min-w-0 flex-1 md:flex md:flex-none`}
      >
        <NavRail user={user} onSettings={() => setModal("settings")} />
        <ConversationList
          chats={chats}
          activeId={activeId}
          user={user}
          onSelect={select}
          onAdd={() => setModal("add")}
          onGroup={() => setModal("group")}
          query={sidebarQuery}
          setQuery={setSidebarQuery}
        />
      </div>
      <section
        onDragOver={(e) => {
          if (e.dataTransfer.types.includes("Files")) {
            e.preventDefault();
            setDragging(true);
          }
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node))
            setDragging(false);
        }}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          const file = e.dataTransfer.files[0];
          if (file) {
            const input =
              document.querySelector<HTMLInputElement>("#chat-drop-input");
            if (input) {
              const transfer = new DataTransfer();
              transfer.items.add(file);
              input.files = transfer.files;
              input.dispatchEvent(new Event("change", { bubbles: true }));
            }
          }
        }}
        className={`relative ${active ? "flex" : "hidden"} min-w-0 flex-1 flex-col bg-white md:flex`}
      >
        {dragging && active && (
          <div className="pointer-events-none absolute inset-3 z-40 grid place-items-center rounded-2xl border-2 border-dashed border-blue-600 bg-blue-50/90 text-lg font-semibold text-blue-700">
            Drop to attach
          </div>
        )}
        {connection === "reconnecting" && (
          <div className="bg-[#fff3d6] px-4 py-1 text-center text-xs text-[#775500]">
            Reconnecting...
          </div>
        )}
        {active ? (
          <>
            <ChatHeader
              chat={active}
              user={user}
              typing={(typing[active.id] || []).some((id) => id !== user.id)}
              onInfo={() => setInfo(!info)}
              onBack={() => select(null)}
              onSearch={() => {
                setSearch(!search);
                setSearchText("");
              }}
            />
            {search && (
              <div className="border-b px-6 py-2">
                <input
                  autoFocus
                  value={searchText}
                  onChange={(e) => setSearchText(e.target.value)}
                  placeholder="Search loaded messages"
                  className="w-full rounded-full bg-[#f1f1f1] px-4 py-2 text-sm outline-none"
                />
              </div>
            )}
            <MessageList
              key={"list-" + active.id}
              chat={active}
              messages={(messages[active.id] || []).filter((message) => {
                if (!searchText) return true;
                const query = searchText.toLowerCase();
                return (
                  message.content.toLowerCase().includes(query) ||
                  message.attachments?.some((item) =>
                    item.original_filename.toLowerCase().includes(query),
                  )
                );
              })}
              onReact={(id, emoji) =>
                sendEvent({
                  type: "message:react",
                  conversation_id: active.id,
                  message_id: id,
                  emoji,
                })
              }
              onRevealQuote={() => setSearchText("")}
              user={user}
              typing={(typing[active.id] || []).some((id) => id !== user.id)}
            />
            <MessageComposer
              key={active.id}
              onSend={send}
              onMedia={sendMedia}
              onTyping={(active) =>
                sendEvent({
                  type: active ? "typing:start" : "typing:stop",
                  conversation_id: activeId,
                })
              }
            />
          </>
        ) : (
          <div className="grid h-full place-items-center text-center text-[#777]">
            <div>
              <MessageCircle
                size={56}
                className="mx-auto mb-4 text-[#2C6BED]"
              />
              <h2 className="text-xl font-semibold text-[#333]">
                Select a conversation
              </h2>
              <p className="mt-1 text-sm">Your messages will appear here.</p>
            </div>
          </div>
        )}
      </section>
      {info && active && (
        <GroupInfoDrawer
          key={active.id}
          chat={active}
          user={user}
          onClose={() => setInfo(false)}
          onUpdate={state.syncGroup}
        />
      )}
      {modal === "add" && (
        <AddContactModal onClose={() => setModal(null)} onOpen={openChat} />
      )}
      {modal === "group" && (
        <CreateGroupModal onClose={() => setModal(null)} onOpen={openChat} />
      )}
      {modal === "settings" && (
        <SettingsModal
          user={user}
          onClose={() => setModal(null)}
          onUpdate={setUser}
          onLogout={logout}
          onShortcuts={() => setShortcuts(true)}
        />
      )}
      {shortcuts && (
        <KeyboardShortcutsModal onClose={() => setShortcuts(false)} />
      )}
      <ToastContainer />
    </main>
  );
}
