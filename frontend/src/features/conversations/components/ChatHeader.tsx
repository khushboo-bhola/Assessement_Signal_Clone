"use client";
import { ArrowLeft, Search, Info, Timer } from "lucide-react";
import { timerBadge } from "@/lib/messagePolish";
import type { Conversation, User } from "@/types";
import { Avatar } from "../../../components/ui/Avatar";

const lastSeenFormat = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});

export function ChatHeader({
  chat,
  user,
  typing,
  onInfo,
  onSearch,
  onBack,
}: {
  chat: Conversation;
  user: User;
  typing: boolean;
  onInfo: () => void;
  onSearch: () => void;
  onBack: () => void;
}) {
  const other = chat.members.find((m) => m.id !== user.id) || chat.members[0];
  const timer = timerBadge(chat.disappearing_timer_seconds);
  const lastSeen = other?.last_seen ? Date.parse(other.last_seen) : NaN;
  let subtitle: React.ReactNode = "Offline";
  if (typing) subtitle = "typing...";
  else if (chat.type === "group") subtitle = `${chat.members.length} members`;
  else if (other?.is_online) subtitle = "Online";
  else if (other?.last_seen && Number.isFinite(lastSeen))
    subtitle = (
      <span>
        Last seen{" "}
        <time dateTime={other.last_seen}>{lastSeenFormat.format(lastSeen)}</time>
      </span>
    );
  return (
    <header className="flex h-[72px] shrink-0 items-center gap-3 border-b border-[#e2e2e2] px-3 sm:px-6">
      <button
        type="button"
        title="Back to chats"
        onClick={onBack}
        className="md:hidden"
      >
        <ArrowLeft size={21} />
      </button>
      <Avatar
        user={{
          ...other,
          display_name: chat.name,
          avatar_initials:
            chat.type === "group"
              ? Array.from(chat.name).slice(0, 2).join("").toUpperCase()
              : other.avatar_initials,
          avatar_color: chat.avatar_color,
        }}
        size={42}
      />
      <div className="min-w-0 flex-1">
        <h2 className="truncate font-semibold">{chat.name}</h2>
        <p
          className={`flex items-center gap-2 text-xs ${typing ? "text-[#2C6BED]" : "text-[#777]"}`}
        >
          {subtitle}
          {timer && (
            <span
              title="Disappearing messages"
              className="inline-flex items-center gap-0.5 text-[#2C6BED]"
            >
              <Timer size={12} /> {timer}
            </span>
          )}
        </p>
      </div>
      <div className="flex gap-3 text-[#555] sm:gap-5">
        <button title="Search in chat" onClick={onSearch}>
          <Search size={21} />
        </button>
        <button title="Chat info" onClick={onInfo}>
          <Info size={21} />
        </button>
      </div>
    </header>
  );
}
