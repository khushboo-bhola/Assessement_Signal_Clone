export type User = {
  has_pin?: boolean;
  requires_pin_setup?: boolean;
  id: string;
  username: string;
  display_name: string;
  avatar_color: string;
  avatar_initials: string;
  is_online: boolean;
  last_seen: string | null;
  role?: GroupRole;
  phone_number?: string | null;
  demo_phone_number?: string | null;
  nickname?: string | null;
  is_contact?: boolean;
};
export type Message = {
  id: string;
  conversation_id: string;
  sender_id: string;
  content: string;
  message_type: "text" | "system" | "image" | "file";
  attachments: Attachment[];
  client_temp_id: string | null;
  created_at: string;
  status: "unconfirmed" | "sending" | "sent" | "delivered" | "read";
  reactions?: MessageReaction[];
  reply_to?: MessageQuote | null;
  expires_at?: string | null;
};
export type MessageReaction = {
  emoji: string;
  user_id: string;
  display_name: string;
  avatar_color: string;
  avatar_initials: string;
};
export type MessageQuote = {
  id: string | null;
  sender_id: string | null;
  sender_name: string | null;
  content: string;
  message_type: Message["message_type"] | null;
  attachment_name: string | null;
  expires_at?: string | null;
  is_unavailable: boolean;
};
export type Conversation = {
  id: string;
  type: "direct" | "group";
  name: string;
  avatar_color: string;
  updated_at: string;
  members: User[];
  last_message: Message | null;
  unread_count: number;
  disappearing_timer_seconds?: number | null;
};
export type Attachment = {
  id: string;
  url: string;
  original_filename: string;
  mime_type: string;
  attachment_type: "image" | "file";
  size_bytes: number;
};

export type GroupRole = "admin" | "member";
export type GroupMemberInput = {
  user_id?: string;
  identifier?: string;
  user_ids?: string[];
  identifiers?: string[];
  save_to_contacts?: boolean;
};
export type GroupMemberResult = Conversation & {
  added_members: User[];
  skipped_already_in_group: User[];
  not_found_identifiers: string[];
};
