"use client";

import { useState, type FormEvent } from "react";
import { ArrowLeft, MessageCircle, ShieldCheck } from "lucide-react";
import { api, type LoginResult } from "@/lib/api";
import { useAuthStore } from "@/store/useAuthStore";

type Step = "phone" | "code" | "pin" | "profile";
const titles = {
  phone: "Sign in with your phone number",
  code: "Enter your demo code",
  pin: "Enter your private PIN",
  profile: "Set up your profile",
};
const actions = {
  phone: "Continue",
  code: "Verify code",
  pin: "Verify PIN",
  profile: "Finish setup",
};
const colors = ["#2C6BED", "#7851B9", "#AE426C", "#C56327", "#16796E", "#46617F"];
const input =
  "mt-2 block w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-base outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100";
const validPhone = /^\+[1-9][0-9]{7,14}$/;
const digits = (value: string) => value.replace(/\D/g, "").slice(0, 6);

export function AuthScreen() {
  const expired = useAuthStore((state) => state.expired);
  const [step, setStep] = useState<Step>("phone");
  const [phoneInput, setPhoneInput] = useState("");
  const [code, setCode] = useState("");
  const [pin, setPin] = useState("");
  const [name, setName] = useState("");
  const [color, setColor] = useState(colors[0]);
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const phone = phoneInput.trim().replace(/[\s()-]/g, "");
  const valid = validPhone.test(phone);
  const blocked =
    busy ||
    (step === "phone" && !valid) ||
    (step === "code" && code.length !== 6) ||
    (step === "pin" && pin.length !== 6) ||
    (step === "profile" && !name.trim());

  function change(next: Step) {
    setStep(next);
    setCode("");
    setPin("");
    setError("");
    useAuthStore.setState({ expired: false });
  }

  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (failure) {
      const message = failure instanceof Error ? failure.message : "Please try again.";
      setError(
        message.includes("Set a sign-in PIN from an existing signed-in session")
          ? "This demo account has no PIN. On a device already signed in, open Settings → Signal PIN and set one. Otherwise, use a new demo number for a separate account. Previous chats won’t transfer."
          : message,
      );
    } finally {
      setBusy(false);
    }
  }

  async function requestCode() {
    await api.requestDemoOtp(phone);
    change("code");
  }

  function finish(result: LoginResult) {
    if ("requires_demo_pin" in result) {
      setToken(result.demo_pin_challenge);
      change("pin");
    } else if ("requires_profile" in result) {
      setToken(result.profile_token);
      change("profile");
    } else {
      useAuthStore.getState().accept(result);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (blocked) return;
    void run(async () => {
      switch (step) {
        case "phone":
          return requestCode();
        case "code":
          return finish(await api.demoOtp(phone, code));
        case "pin":
          return finish(await api.verifyDemoPIN(token, pin));
        case "profile":
          return finish(await api.complete(token, name.trim(), color));
      }
    });
  }

  return (
    <main className="grid min-h-screen place-items-center bg-[#f3f6fc] p-4 text-slate-900">
      {expired && (
        <p
          role="status"
          className="fixed top-4 rounded-xl bg-slate-900 px-5 py-3 text-sm text-white shadow-lg"
        >
          Session expired. Please sign in again.
        </p>
      )}
      <form
        key={step}
        onSubmit={submit}
        className="relative w-full max-w-[440px] space-y-5 rounded-3xl border border-slate-100 bg-white p-7 shadow-xl shadow-blue-950/10 sm:p-9"
      >
        {step !== "phone" && (
          <button
            type="button"
            aria-label="Back to phone number"
            disabled={busy}
            onClick={() => change("phone")}
            className="absolute left-6 top-7 rounded-full bg-slate-100 p-2"
          >
            <ArrowLeft size={18} />
          </button>
        )}
        <div className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-[#2c6bed] text-white">
          {step === "pin" ? <ShieldCheck size={31} /> : <MessageCircle size={31} />}
        </div>
        <h1 className="text-center text-2xl font-bold tracking-tight">
          {titles[step]}
        </h1>
        {step === "phone" && (
          <div>
            <label className="block text-sm font-medium">
              Phone number
              <input
                autoFocus
                autoComplete="off"
                type="tel"
                required
                value={phoneInput}
                onChange={(event) => {
                  setPhoneInput(event.target.value);
                  setError("");
                }}
                aria-invalid={!!phoneInput && !valid}
                aria-describedby="demo-phone-hint"
                placeholder="+1 (202) 555-0101"
                maxLength={25}
                className={input}
              />
            </label>
            <p
              id="demo-phone-hint"
              className={`mt-2 block text-xs font-normal ${phoneInput && !valid ? "text-red-700" : "text-slate-500"}`}
            >
              Independent chat demo. Use fictional numbers only. No SMS is sent.
            </p>
            <button
              type="button"
              disabled={busy}
              className="mt-3 text-sm font-semibold text-blue-700 hover:underline"
              onClick={() => {
                const bytes = crypto.getRandomValues(new Uint32Array(1));
                setPhoneInput("+999" + String(bytes[0]).padStart(10, "0"));
                setError("");
              }}
            >
              Use a new demo number
            </button>
          </div>
        )}
        {step === "code" && (
          <>
            <p className="text-sm text-slate-600">
              Enter the shared demo code <strong>123456</strong> for {phone}.
            </p>
            <label className="block text-sm">
              Verification code
              <input
                autoFocus
                required
                autoComplete="one-time-code"
                inputMode="numeric"
                pattern="[0-9]{6}"
                value={code}
                onChange={(event) => setCode(digits(event.target.value))}
                className={input}
              />
            </label>
            <button
              type="button"
              disabled={busy}
              onClick={() => void run(requestCode)}
              className="text-xs font-semibold text-blue-700"
            >
              Resend code
            </button>
          </>
        )}
        {step === "pin" && (
          <label className="block text-sm">
            Signal PIN
            <input
              autoFocus
              required
              type="password"
              autoComplete="off"
              inputMode="numeric"
              pattern="[0-9]{6}"
              placeholder="6 digits"
              value={pin}
              onChange={(event) => setPin(digits(event.target.value))}
              className={input}
            />
          </label>
        )}
        {step === "profile" && (
          <>
            <label className="block text-sm">
              Display name
              <input
                autoFocus
                autoComplete="name"
                required
                value={name}
                maxLength={60}
                onChange={(event) => setName(event.target.value)}
                className={input}
              />
            </label>
            <fieldset>
              <legend className="mb-2 text-sm">Avatar color</legend>
              <div className="flex gap-3">
                {colors.map((value) => (
                  <button
                    key={value}
                    type="button"
                    aria-label={"Choose " + value}
                    aria-pressed={color === value}
                    onClick={() => setColor(value)}
                    className={`h-8 w-8 rounded-full ${color === value ? "ring-2 ring-blue-600 ring-offset-2" : ""}`}
                    style={{ background: value }}
                  />
                ))}
              </div>
            </fieldset>
          </>
        )}
        {error && (
          <p role="alert" className="text-sm text-red-700">
            {error}
          </p>
        )}
        <button
          disabled={blocked}
          className="w-full rounded-xl bg-[#2c6bed] p-3 font-semibold text-white disabled:opacity-50"
        >
          {busy ? "Please wait…" : actions[step]}
        </button>
      </form>
    </main>
  );
}
