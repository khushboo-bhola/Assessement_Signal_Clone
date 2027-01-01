"use client";
import { useEffect, useState } from "react";
import { Bell, Keyboard, Moon, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import type { User } from "@/types";
import { Avatar } from "@/components/ui/Avatar";
import { Modal } from "../../../components/ui/Modal";
import { formatContactPhone } from "../../../components/ui/ContactIdentity";

const tabs = ["Profile", "Privacy", "Notifications"] as const;
const field =
  "mt-1 block w-full rounded-xl border border-slate-300 p-2.5 text-sm focus:outline-blue-600";
const button =
  "rounded-xl bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-50";
export function SettingsModal({
  user,
  onUpdate,
  onLogout,
  onClose,
  onShortcuts,
}: {
  user: User;
  onUpdate: (u: User) => void;
  onLogout: () => void;
  onClose: () => void;
  onShortcuts: () => void;
}) {
  const [tab, setTab] = useState<(typeof tabs)[number]>("Profile");
  const [name, setName] = useState(user.display_name),
    [avatarColor, setAvatarColor] = useState(user.avatar_color);
  const [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [busy, setBusy] = useState(false);
  const [pin, setPin] = useState(""),
    [current, setCurrent] = useState(""),
    [editingPIN, setEditingPIN] = useState(false);
  const [darkTheme, setDarkTheme] = useState(false);
  useEffect(() => {
    setDarkTheme(document.documentElement.classList.contains("dark"));
  }, []);
  function toggleTheme() {
    const next = !darkTheme;
    setDarkTheme(next);
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("signal-theme", next ? "dark" : "light");
  }
  function reset() {
    setEditingPIN(false);
    setPin("");
    setCurrent("");
    setError("");
    setNotice("");
  }
  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function pinField(label: string, value: string, change: (s: string) => void) {
    return (
      <label className="block text-sm">
        {label}
        <input
          type="password"
          inputMode="numeric"
          required
          autoComplete="off"
          pattern="[0-9]{6}"
          value={value}
          onChange={(e) =>
            change(e.target.value.replace(/[^0-9]/g, "").slice(0, 6))
          }
          placeholder="6 digits"
          className={field}
        />
      </label>
    );
  }
  return (
    <Modal title="Settings" onClose={onClose}>
      <button
        type="button"
        onClick={onShortcuts}
        className="mb-3 flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm text-[#2359bd] hover:bg-[#edf3ff]"
      >
        <Keyboard size={17} /> Keyboard Shortcuts
      </button>
      <button
        type="button"
        role="switch"
        aria-checked={darkTheme}
        aria-label="Dark theme"
        onClick={toggleTheme}
        className="mb-4 flex w-full items-center gap-3 rounded-xl border border-slate-200 px-3 py-2.5 text-sm"
      >
        <Moon size={18} />
        <span className="flex-1 text-left">Dark theme</span>
        <span
          className={`flex h-6 w-11 items-center rounded-full p-1 transition ${darkTheme ? "justify-end bg-blue-600" : "bg-slate-300"}`}
        >
          <span className="h-4 w-4 rounded-full bg-white" />
        </span>
      </button>
      <div className="mb-5 flex gap-1 rounded-xl bg-slate-100 p-1">
        {tabs.filter((t) => t !== "Privacy" || user.demo_phone_number).map((t) => (
          <button
            key={t}
            disabled={busy}
            aria-pressed={tab === t}
            onClick={() => {
              setTab(t);
              reset();
            }}
            className={`flex-1 whitespace-nowrap rounded-lg px-2 py-2 text-xs font-semibold ${tab === t ? "bg-white text-blue-700 shadow-sm" : "text-slate-600"}`}
          >
            {t}
          </button>
        ))}
      </div>
      <div className="max-h-[56vh] space-y-4 overflow-y-auto px-1 py-1">
        {tab === "Profile" && (
          <>
            <div className="flex items-center gap-3">
              <Avatar user={{ ...user, avatar_color: avatarColor }} size={48} />
              <label className="flex items-center gap-2 text-sm">
                Avatar color
                <input
                  type="color"
                  value={avatarColor}
                  onChange={(e) => setAvatarColor(e.target.value)}
                  className="h-8 w-10 cursor-pointer rounded border border-slate-300"
                />
              </label>
            </div>
            {(user.demo_phone_number || user.phone_number) && (
              <p className="text-sm text-slate-500">
                {formatContactPhone(user.demo_phone_number || user.phone_number)}
              </p>
            )}
            <label className="block text-sm">
              Display name
              <input
                value={name}
                maxLength={60}
                className={field}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <button
              className={button}
              disabled={busy || !name.trim()}
              onClick={() =>
                run(async () => {
                  onUpdate(
                    await api.profile({
                      display_name: name.trim(),
                      avatar_color: avatarColor,
                    }),
                  );
                  onClose();
                })
              }
            >
              Save profile
            </button>
          </>
        )}
        {tab === "Privacy" && (
          <>
            <div className="flex items-center gap-2">
              <ShieldCheck className="shrink-0 text-blue-700" size={20} />
              <strong className="text-sm">Signal PIN</strong>
            </div>
            <p className="text-sm leading-5 text-slate-600">
              Use a private six-digit PIN to sign in to this account. Choose a
              PIN different from the shared demo code.
            </p>
            {!editingPIN && (
              <button
                type="button"
                className="text-sm font-semibold text-blue-700"
                onClick={() => setEditingPIN(true)}
              >
                {user.has_pin ? "Change PIN" : "Set PIN"}
              </button>
            )}
            {editingPIN && (
              <form
                className="space-y-3"
                onSubmit={(e) => {
                  e.preventDefault();
                  void run(async () => {
                    onUpdate(await api.setPin(pin, current || undefined));
                    reset();
                    setNotice("Your PIN was saved.");
                  });
                }}
              >
                {user.has_pin && pinField("Current PIN", current, setCurrent)}
                {pinField("New PIN", pin, setPin)}
                <button className={button} disabled={busy}>
                  Save PIN
                </button>
                <button type="button" onClick={reset} className="ml-4 text-sm">
                  Cancel
                </button>
              </form>
            )}
          </>
        )}
        {tab === "Notifications" && (
          <div className="flex items-center gap-3 rounded-xl border border-slate-200 p-3">
            <Bell size={20} className="shrink-0 text-blue-700" />
            <div>
              <h3 className="text-sm font-semibold">Notification preferences</h3>
              <p className="text-sm text-slate-500">Coming Soon</p>
            </div>
          </div>
        )}
      </div>
      {error && (
        <p role="alert" className="mt-3 text-sm text-red-700">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="mt-3 text-sm text-green-700">
          {notice}
        </p>
      )}
      <button
        className="mt-6 text-sm font-medium text-red-700"
        onClick={() => onLogout()}
      >
        Log out
      </button>
    </Modal>
  );
}
