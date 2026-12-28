import { useState } from "react";
import type { FormEvent } from "react";
import { ArrowRight, LockKeyhole, Mail, ShieldCheck } from "lucide-react";
import {
  confirmEmailRegistration,
  registerWithEmail,
  signInWithEmail,
} from "../lib/cognito";
import { fetchAuthSession } from "@aws-amplify/auth";

type Props = { onAuthenticated: (token: string) => void };

export default function AuthScreen({ onAuthenticated }: Props) {
  const [mode, setMode] = useState<"signin" | "signup" | "confirm">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setMessage("");
    try {
      if (mode === "signup") {
        const step = await registerWithEmail(email, password);
        if (step === "CONFIRM_SIGN_UP") {
          setMode("confirm");
          setMessage("Check your email for the verification code.");
        } else {
          setMessage("Account created. Sign in to continue.");
          setMode("signin");
        }
      } else if (mode === "confirm") {
        await confirmEmailRegistration(email, code);
        setMode("signin");
        setMessage("Email verified. Sign in to continue.");
      } else {
        const step = await signInWithEmail(email, password);
        if (step !== "DONE") throw new Error("Additional sign-in verification is required. Complete the configured Cognito challenge before continuing.");
        const session = await fetchAuthSession();
        const token = session.tokens?.accessToken.toString();
        if (!token) throw new Error("Cognito did not return an access token.");
        onAuthenticated(token);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Authentication could not be completed.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="auth-screen">
    <div className="auth-card">
      <div className="auth-mark"><ShieldCheck size={24} /></div>
      <div className="eyebrow">SECURE WORKSPACE ACCESS</div>
      <h2>{mode === "signup" ? "Create your account" : mode === "confirm" ? "Verify your email" : "Sign in to VoiceStudio"}</h2>
      <p className="muted">{mode === "confirm" ? "Enter the verification code sent to your email address." : "Your recordings and voice profile metadata are scoped to your authenticated account."}</p>
      <form onSubmit={submit}>
        <label className="auth-label"><Mail size={15} /> Email address</label>
        <input className="auth-input" type="email" autoComplete="email" required value={email} onChange={(event) => setEmail(event.target.value)} disabled={mode === "confirm"} />
        {mode !== "confirm" && <>
          <label className="auth-label"><LockKeyhole size={15} /> Password</label>
          <input className="auth-input" type="password" autoComplete={mode === "signup" ? "new-password" : "current-password"} minLength={12} required value={password} onChange={(event) => setPassword(event.target.value)} />
          {mode === "signup" && <p className="fine-print">Use at least 12 characters. Cognito applies the configured password policy.</p>}
        </>}
        {mode === "confirm" && <>
          <label className="auth-label">Verification code</label>
          <input className="auth-input" inputMode="numeric" autoComplete="one-time-code" required value={code} onChange={(event) => setCode(event.target.value)} />
        </>}
        {error && <div className="error-message" role="alert">{error}</div>}
        {message && <p className="auth-message" role="status">{message}</p>}
        <button className="primary-button" type="submit" disabled={busy}>{busy ? "Please wait…" : mode === "signup" ? "Create account" : mode === "confirm" ? "Verify email" : "Sign in"} <ArrowRight size={16} /></button>
      </form>
      {mode !== "confirm" && <button className="text-button auth-switch" onClick={() => { setMode(mode === "signin" ? "signup" : "signin"); setError(""); setMessage(""); }}>{mode === "signin" ? "Need an account? Sign up" : "Already registered? Sign in"}</button>}
      {mode === "confirm" && <button className="text-button auth-switch" onClick={() => setMode("signin")}>Back to sign in</button>}
      <div className="auth-security"><ShieldCheck size={14} /> Authentication handled by Amazon Cognito</div>
    </div>
  </div>;
}
