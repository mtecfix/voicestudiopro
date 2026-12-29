import { useEffect, useMemo, useRef, useState } from "react";
import AuthScreen from "./components/AuthScreen";
import { cognitoConfigured, getAuthenticatedUserId, restoreAccessToken, signOutUser } from "./lib/cognito";
import { completeAudioUpload, createConsentRecord, createRecordingSession, createUploadIntent, getRecordingSessionQa, uploadAudioBlob, type SessionQaReport } from "./lib/recordingApi";
import { resumePendingUpload } from "./lib/uploadRecovery";
import { clearPendingUploads, deletePendingUpload, listPendingUploads, savePendingUpload, PENDING_UPLOAD_TTL_MS, type PendingUploadRecord } from "./lib/pendingUploadStore";
import { analyzeAudioBlob, getAudioQualityFindings, type AudioQualityMetrics } from "./lib/audioQuality";
import {
  ArrowLeft, ArrowRight, AudioLines, Check, CheckCircle2, CircleHelp,
  Headphones, Mic, MicOff, Pause, Play, ShieldCheck, Sparkles, Trash2,
  UploadCloud, Volume2, Waves,
} from "lucide-react";

type Step = "consent" | "setup" | "record" | "review";
type Prompt = { title: string; text: string; hint: string };

const prompts: Prompt[] = [
  {
    title: "Natural introduction",
    text: "Hello, my name is [your name]. I enjoy sharing ideas clearly and having thoughtful conversations. Today I'm recording a sample of my natural speaking voice.",
    hint: "Speak naturally, as if introducing yourself to a new colleague.",
  },
  {
    title: "Numbers and everyday phrases",
    text: "The meeting starts at nine thirty. Please bring three notebooks, twenty-four folders, and the latest project update.",
    hint: "Keep the numbers distinct and pronounce each phrase comfortably.",
  },
  {
    title: "Questions and emphasis",
    text: "What would make this project successful? Which details should we review first, and how can we make the next step easier?",
    hint: "Use natural question intonation; avoid acting or imitating another speaker.",
  },
  {
    title: "Warm and explanatory",
    text: "Let me walk you through the idea. We can take this one step at a time, look at the important details, and make a clear plan together.",
    hint: "Aim for a calm, warm, conversational delivery.",
  },
];

const mimeCandidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];

function formatTime(seconds: number) {
  const mins = Math.floor(seconds / 60).toString().padStart(2, "0");
  const secs = Math.floor(seconds % 60).toString().padStart(2, "0");
  return `${mins}:${secs}`;
}

export default function App() {
  const [step, setStep] = useState<Step>("consent");
  const [authReady, setAuthReady] = useState(!cognitoConfigured);
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [ownerId, setOwnerId] = useState<string | null>(null);
  const [pendingUploads, setPendingUploads] = useState<PendingUploadRecord[]>([]);
  const [recoveryEnabled, setRecoveryEnabled] = useState(false);
  const [recoveringAssetId, setRecoveringAssetId] = useState<string | null>(null);
  const [consentId, setConsentId] = useState<string | null>(null);
  const [recordingSessionId, setRecordingSessionId] = useState<string | null>(null);
  const [consentBusy, setConsentBusy] = useState(false);
  const [uploadState, setUploadState] = useState<"idle" | "uploading" | "complete" | "error">("idle");
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadError, setUploadError] = useState("");
  const [serverQa, setServerQa] = useState<SessionQaReport | null>(null);
  const [qaError, setQaError] = useState("");
  const [authorized, setAuthorized] = useState(false);
  const [speakerOwnVoice, setSpeakerOwnVoice] = useState(true);
  const [micReady, setMicReady] = useState(false);
  const [micError, setMicError] = useState("");
  const [recording, setRecording] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [promptIndex, setPromptIndex] = useState(0);
  const [clips, setClips] = useState<Record<number, string>>({});
  const [qualityMetrics, setQualityMetrics] = useState<Record<number, AudioQualityMetrics>>({});
  const [notice, setNotice] = useState("Your recordings stay in this browser prototype. No upload is configured.");
  const [sessionStartedAt] = useState(() => new Date().toISOString());
  const streamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<BlobPart[]>([]);
  const timerRef = useRef<number | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const clipUrl = clips[promptIndex];

  useEffect(() => {
    let active = true;
    if (!cognitoConfigured) return;
    restoreAccessToken().then((token) => {
      if (!active) return;
      setAccessToken(token);
      setAuthReady(true);
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!accessToken) {
      setOwnerId(null);
      setPendingUploads([]);
      return;
    }
    let active = true;
    getAuthenticatedUserId().then((id) => {
      if (active) setOwnerId(id);
    });
    return () => { active = false; };
  }, [accessToken]);

  useEffect(() => {
    if (!ownerId) return;
    let active = true;
    listPendingUploads(ownerId).then((items) => {
      if (active) setPendingUploads(items);
    }).catch((error) => {
      if (active) setUploadError(error instanceof Error ? error.message : "Local upload recovery could not be read.");
    });
    return () => { active = false; };
  }, [ownerId]);

  async function handleSignOut() {
    try {
      await signOutUser();
      if (ownerId) await clearPendingUploads(ownerId).catch(() => undefined);
    } finally {
      if (ownerId) await clearPendingUploads(ownerId).catch(() => undefined);
      if (timerRef.current) window.clearInterval(timerRef.current);
      timerRef.current = null;
      if (recorderRef.current?.state === "recording") { recorderRef.current.onstop = null; recorderRef.current.stop(); }
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
      Object.values(clips).forEach((url) => URL.revokeObjectURL(url));
      setClips({});
      setQualityMetrics({});
      setMicReady(false);
      setRecording(false);
      setAuthorized(false);
      setConsentId(null);
      setRecordingSessionId(null);
      setAccessToken(null);
      setStep("consent");
    }
  }

  async function continueFromConsent() {
    if (!authorized || consentBusy) return;
    if (cognitoConfigured) {
      if (!accessToken || !import.meta.env.VITE_API_BASE_URL) {
        setMicError("Authentication or API configuration is incomplete. Check the deployed environment settings.");
        return;
      }
      setConsentBusy(true);
      setMicError("");
      try {
        const record = await createConsentRecord(import.meta.env.VITE_API_BASE_URL, accessToken, {
          speakerType: speakerOwnVoice ? "own_voice" : "explicitly_authorized_speaker",
          termsVersion: "voice-consent-1",
          purposes: ["recording_capture"],
          authorizationConfirmed: true,
        });
        setConsentId(record.consentId);
        const session = await createRecordingSession(import.meta.env.VITE_API_BASE_URL, accessToken, {
          consentId: record.consentId,
          speakerType: speakerOwnVoice ? "own_voice" : "explicitly_authorized_speaker",
          authorizationConfirmed: true,
        });
        setRecordingSessionId(session.sessionId);
        setServerQa(null);
        setQaError("");
      } catch (error) {
        setMicError(error instanceof Error ? error.message : "Consent could not be saved.");
        setConsentBusy(false);
        return;
      }
      setConsentBusy(false);
    }
    setStep("setup");
  }

  const steps = useMemo(
    () => [
      { id: "consent", label: "Authorization" },
      { id: "setup", label: "Microphone" },
      { id: "record", label: "Recording" },
      { id: "review", label: "Review" },
    ],
    [],
  );

  useEffect(() => () => {
    if (timerRef.current) window.clearInterval(timerRef.current);
    streamRef.current?.getTracks().forEach((track) => track.stop());
    Object.values(clips).forEach((url) => URL.revokeObjectURL(url));
  }, []);

  async function enableMicrophone() {
    setMicError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: false },
      });
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = stream;
      setMicReady(true);
      setNotice("Microphone permission granted. Make a short test recording before continuing.");
    } catch (error) {
      const name = error instanceof DOMException ? error.name : "UnknownError";
      setMicError(name === "NotAllowedError"
        ? "Microphone access was blocked. Allow microphone access in your browser settings and try again."
        : "The microphone could not be opened. Check that a device is connected and not in use by another app.");
    }
  }

  function startRecording() {
    const stream = streamRef.current;
    if (!stream) {
      setMicError("Enable your microphone before recording.");
      return;
    }
    const mimeType = mimeCandidates.find((candidate) => MediaRecorder.isTypeSupported(candidate));
    try {
      chunksRef.current = [];
      const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      recorderRef.current = recorder;
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data);
      };
      recorder.onstop = () => {
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || "audio/webm" });
        const url = URL.createObjectURL(blob);
        setQualityMetrics((current) => {
          const next = { ...current };
          delete next[promptIndex];
          return next;
        });
        void analyzeAudioBlob(blob).then((metrics) => {
          setQualityMetrics((current) => ({ ...current, [promptIndex]: metrics }));
        }).catch(() => {
          setNotice("Segment captured. Browser audio analysis was unavailable; listen back carefully.");
        });
        setUploadState("idle");
        setUploadError("");
        setClips((current) => {
          const previous = current[promptIndex];
          if (previous) URL.revokeObjectURL(previous);
          return { ...current, [promptIndex]: url };
        });
        setNotice("Segment captured locally. Listen back, then keep it or record again.");
      };
      recorder.start(250);
      setElapsed(0);
      setRecording(true);
      timerRef.current = window.setInterval(() => setElapsed((value) => value + 1), 1000);
    } catch {
      setMicError("This browser could not start an audio recording. Try a current version of Chrome, Edge, Firefox or Safari.");
    }
  }

  function stopRecording() {
    if (timerRef.current) window.clearInterval(timerRef.current);
    timerRef.current = null;
    if (recorderRef.current?.state === "recording") recorderRef.current.stop();
    setRecording(false);
  }

  function removeClip() {
    if (!clipUrl) return;
    URL.revokeObjectURL(clipUrl);
    setUploadState("idle");
    setUploadError("");
    setClips((current) => {
      const next = { ...current };
      delete next[promptIndex];
      return next;
    });
    setQualityMetrics((current) => {
      const next = { ...current };
      delete next[promptIndex];
      return next;
    });
  }

  function playClip() {
    if (!clipUrl || !audioRef.current) return;
    audioRef.current.src = clipUrl;
    void audioRef.current.play();
  }

  function exportSessionManifest() {
    const manifest = {
      schemaVersion: "1.0",
      product: "VoiceStudio Pro",
      sessionStartedAt,
      exportedAt: new Date().toISOString(),
      authorization: {
        speakerType: speakerOwnVoice ? "own_voice" : "explicitly_authorized_speaker",
        confirmed: authorized,
      },
      storage: uploadState === "complete" ? "private_s3" : "browser_local_only",
      uploadConfigured: cognitoConfigured && Boolean(recordingSessionId),
      uploadState,
      consentReference: consentId,
      recordingSessionId,
      segments: prompts.map((prompt, index) => ({
        segmentNumber: index + 1,
        title: prompt.title,
        captured: Boolean(clips[index]),
      })),
    };
    const blob = new Blob([JSON.stringify(manifest, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "voicestudio-session-manifest.json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    setNotice(uploadState === "complete" ? "Session manifest exported. Audio segments are stored in private S3." : "Session manifest exported. Audio files remain in this browser session.");
  }

  async function refreshPendingUploads() {
    if (!ownerId) return;
    const items = await listPendingUploads(ownerId);
    setPendingUploads(items);
  }

  async function resumeSavedUpload(record: PendingUploadRecord) {
    if (!accessToken || !ownerId || recoveringAssetId) return;
    setRecoveringAssetId(record.assetId);
    setUploadState("uploading");
    setUploadProgress(0);
    setUploadError("");
    try {
      await resumePendingUpload(
        import.meta.env.VITE_API_BASE_URL,
        accessToken,
        record,
        (uploadedBytes) => {
          setUploadProgress(Math.min(99, Math.round((uploadedBytes / Math.max(1, record.blob.size)) * 100)));
        },
      );
      await refreshPendingUploads();
      try {
        const report = await getRecordingSessionQa(import.meta.env.VITE_API_BASE_URL, accessToken, record.sessionId);
        setServerQa(report);
        setQaError("");
      } catch (error) {
        setQaError(error instanceof Error ? error.message : "The completeness report could not be loaded.");
      }
      setUploadProgress(100);
      setUploadState("complete");
      setNotice("The interrupted upload was resumed and completed. Its temporary browser copy was removed.");
    } catch (error) {
      setUploadState("error");
      setUploadError(error instanceof Error ? error.message : "The saved upload could not be resumed.");
    } finally {
      setRecoveringAssetId(null);
    }
  }

  async function discardSavedUpload(record: PendingUploadRecord) {
    if (!accessToken || recoveringAssetId) return;
    setRecoveringAssetId(record.assetId);
    try {
      await fetch(import.meta.env.VITE_API_BASE_URL.replace(/\/+$/, "") +
        `/recording-sessions/${encodeURIComponent(record.sessionId)}/assets/${encodeURIComponent(record.assetId)}/cancel`, {
        method: "POST",
        headers: { authorization: `Bearer ${accessToken}`, "content-type": "application/json" },
        body: "{}",
      });
    } catch {
      // The local audio is still removed at the user's request. The server's
      // incomplete-multipart lifecycle rule remains the fallback cleanup.
    } finally {
      await deletePendingUpload(record.assetId).catch(() => undefined);
      await refreshPendingUploads().catch(() => undefined);
      setRecoveringAssetId(null);
      setNotice("The saved browser audio copy was removed. Any unfinished server upload is subject to the bucket's incomplete-upload cleanup policy.");
    }
  }

  async function uploadSessionAudio() {
    if (!cognitoConfigured || !accessToken || !recordingSessionId || uploadState === "uploading") return;
    setUploadState("uploading");
    setUploadProgress(0);
    setUploadError("");
    const entries = Object.entries(clips);
    let uploaded = 0;
    try {
      for (const [index, url] of entries) {
        const blob = await fetch(url).then((result) => {
          if (!result.ok) throw new Error("A locally captured audio segment could not be read.");
          return result.blob();
        });
        const contentType = blob.type || "audio/webm";
        const segmentId = "segment-" + String(Number(index) + 1).padStart(2, "0");
        const intent = await createUploadIntent(import.meta.env.VITE_API_BASE_URL, accessToken, recordingSessionId, {
          contentType,
          expectedSizeBytes: blob.size,
          segmentId,
        });
        if (recoveryEnabled) {
          if (!ownerId) throw new Error("Could not verify the signed-in account for local recovery. Sign in again or turn off local recovery.");
          const createdAt = Date.now();
          await savePendingUpload({
            assetId: intent.assetId,
            sessionId: recordingSessionId,
            ownerId,
            segmentId,
            contentType,
            partSizeBytes: intent.partSizeBytes,
            blob,
            createdAt,
            expiresAt: createdAt + PENDING_UPLOAD_TTL_MS,
          });
          await refreshPendingUploads();
        }
        const parts = await uploadAudioBlob(intent, blob, (partBytes, totalBytes) => {
          const overall = ((uploaded + partBytes / totalBytes) / entries.length) * 100;
          setUploadProgress(Math.min(99, Math.round(overall)));
        });
        await completeAudioUpload(import.meta.env.VITE_API_BASE_URL, accessToken, recordingSessionId, intent.assetId, parts);
        if (recoveryEnabled) {
          await deletePendingUpload(intent.assetId);
          await refreshPendingUploads();
        }
        uploaded += 1;
        setUploadProgress(Math.round((uploaded / entries.length) * 100));
      }
      setUploadState("complete");
      try {
        const report = await getRecordingSessionQa(import.meta.env.VITE_API_BASE_URL, accessToken, recordingSessionId);
        setServerQa(report);
        setQaError("");
      } catch (error) {
        setQaError(error instanceof Error ? error.message : "The completeness report could not be loaded.");
      }
      setNotice("Audio segments uploaded to your private S3 storage. Temporary recovery copies were removed. Full acoustic QA has not run yet.");
    } catch (error) {
      setUploadState("error");
      setUploadError(error instanceof Error ? error.message : "Secure upload failed.");
    }
  }

  function nextPrompt() {
    if (promptIndex < prompts.length - 1) setPromptIndex((value) => value + 1);
    else setStep("review");
  }

  const completed = Object.keys(clips).length;

  if (!authReady) return <div className="auth-screen"><div className="auth-card">Restoring secure session…</div></div>;
  if (cognitoConfigured && !accessToken) return <AuthScreen onAuthenticated={(token) => setAccessToken(token)} />;

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="VoiceStudio Pro home">
          <span className="brand-mark"><Waves size={21} /></span>
          <span>voice<span className="brand-light">studio</span><small>PRO</small></span>
        </a>
        <div className="topbar-right"><span className="secure"><ShieldCheck size={15} /> {cognitoConfigured ? "Authenticated session" : "Private local session"}</span>{accessToken && <button className="text-button" onClick={() => { void handleSignOut(); }}>Sign out</button>}<span className="avatar">VS</span></div>
      </header>

      <main className="main-layout">
        <aside className="sidebar">
          <div className="eyebrow">VOICE PROFILE SETUP</div>
          <h1>Capture your<br /><em>natural voice.</em></h1>
          <p className="sidebar-copy">A guided recording experience to prepare a clean, consistent voice dataset.</p>
          <div className="step-list">
            {steps.map((item, index) => {
              const active = item.id === step;
              const done = steps.findIndex((s) => s.id === step) > index;
              return <div className={`step-item ${active ? "active" : ""} ${done ? "done" : ""}`} key={item.id}>
                <span className="step-number">{done ? <Check size={15} /> : index + 1}</span>
                <span>{item.label}</span>
              </div>;
            })}
          </div>
          <div className="sidebar-note"><Sparkles size={16} /><span>Tip: A quiet room and a consistent mic distance make a meaningful difference.</span></div>
        </aside>

        <section className="workspace">
          <div className="workspace-head">
            <div><div className="eyebrow">YOUR VOICE WORKSPACE</div><h2>{step === "consent" ? "Before we begin" : step === "setup" ? "Set up your microphone" : step === "record" ? "Guided voice capture" : "Review your recordings"}</h2></div>
            <div className="session-tag"><span className="live-dot" /> SESSION IN PROGRESS</div>
          </div>
          {serverQa && <div className="upload-card qa-card">
            <div><strong>Server-side segment completeness</strong><p className="muted">This checks required segment coverage only; acoustic decoding and speech QA have not run.</p></div>
            <div className="qa-summary"><b>{serverQa.coveragePercent}%</b><span>{serverQa.completedSegmentCount} of {serverQa.requiredSegmentCount} required segments uploaded</span></div>
            <div className="upload-track"><span style={{ width: serverQa.coveragePercent + "%" }} /></div>
            <span className="qa-status">Status: {serverQa.status.replaceAll("_", " ")}</span>
            {serverQa.missingSegmentIds.length > 0 && <span className="qa-finding">Missing: {serverQa.missingSegmentIds.join(", ")}</span>}
            {serverQa.pendingSegmentIds.length > 0 && <span className="qa-finding">Still uploading: {serverQa.pendingSegmentIds.join(", ")}</span>}
            {serverQa.retakeSegmentIds.length > 0 && <span className="qa-finding">Retake required: {serverQa.retakeSegmentIds.join(", ")}</span>}
            {serverQa.duplicateSegmentIds.length > 0 && <span className="qa-finding">Duplicate uploaded segments: {serverQa.duplicateSegmentIds.join(", ")}</span>}
            {qaError && <div className="error-message" role="alert">{qaError}</div>}
          </div>}
          {qaError && !serverQa && <div className="upload-card"><div className="error-message" role="alert">The server completeness report could not be loaded: {qaError}</div></div>}
          {cognitoConfigured && pendingUploads.length > 0 && <div className="upload-card recovery-card">
            <div><strong>Interrupted uploads saved on this device</strong><p className="muted">These audio copies belong to the signed-in account and can be resumed without recording again.</p></div>
            {pendingUploads.map((item) => <div className="pending-upload-row" key={item.assetId}>
              <div><b>{item.segmentId}</b><small>{(item.blob.size / (1024 * 1024)).toFixed(1)} MiB · expires {new Date(item.expiresAt).toLocaleString()}</small></div>
              <div className="pending-upload-actions">
                <button className="secondary-button compact" disabled={Boolean(recoveringAssetId)} onClick={() => { void resumeSavedUpload(item); }}>{recoveringAssetId === item.assetId ? "Resuming…" : "Resume upload"}</button>
                <button className="text-button" disabled={Boolean(recoveringAssetId)} onClick={() => { void discardSavedUpload(item); }}>Remove local copy</button>
              </div>
            </div>)}
            {uploadState === "uploading" && <div className="upload-track"><span style={{ width: uploadProgress + "%" }} /></div>}
            {uploadState === "uploading" && <span className="upload-caption">{uploadProgress}% uploaded</span>}
            {uploadError && <div className="error-message" role="alert">{uploadError}</div>}
          </div>}

          {step === "consent" && <div className="panel consent-panel">
            <div className="panel-icon"><ShieldCheck size={23} /></div>
            <h3>Your voice. Your authorization.</h3>
            <p className="muted">Voice recordings can be used to create a synthetic representation of a person's voice. Please review the authorization below before continuing.</p>
            <div className="notice-box"><ShieldCheck size={18} /><div><strong>Consent is separate from microphone permission.</strong><p>{cognitoConfigured ? "Your authorization record is saved to your account. You can choose to upload captured audio from the review screen." : "This prototype records only in your browser. It does not upload audio to a server or create a voice model."}</p></div></div>
            <label className="choice-row"><input type="radio" checked={speakerOwnVoice} onChange={() => setSpeakerOwnVoice(true)} /> I am recording my own voice.</label>
            <label className="choice-row"><input type="radio" checked={!speakerOwnVoice} onChange={() => setSpeakerOwnVoice(false)} /> I have explicit authorization from the speaker.</label>
            <label className="check-row"><input type="checkbox" checked={authorized} onChange={(event) => setAuthorized(event.target.checked)} /><span>I confirm I have the right and explicit authorization to record this voice for capture and review. I understand this does not authorize voice-profile creation or third-party AI generation; those uses require separate consent and may require provider verification.</span></label>
            {micError && <div className="error-message" role="alert">{micError}</div>}<button className="primary-button" disabled={!authorized || consentBusy} onClick={() => { void continueFromConsent(); }}>{consentBusy ? "Saving authorization…" : "Continue to microphone setup"} <ArrowRight size={17} /></button>
            <p className="fine-print"><CircleHelp size={14} /> This prototype does not constitute legal advice or provider approval.</p>
          </div>}

          {step === "setup" && <div className="panel setup-panel">
            <div className="mic-illustration"><div className="mic-ring"><Mic size={30} /></div><span className={micReady ? "status-pill ready" : "status-pill"}>{micReady ? "MICROPHONE READY" : "AWAITING PERMISSION"}</span></div>
            <h3>Find your best recording environment</h3>
            <p className="muted center">Use a quiet room, keep a steady distance from your microphone, and speak at your normal volume.</p>
            <div className="setup-checks"><div><Volume2 size={18} /><span>Reduce background noise</span><CheckCircle2 size={16} /></div><div><Headphones size={18} /><span>Use headphones if available</span><CheckCircle2 size={16} /></div><div><AudioLines size={18} /><span>Keep your mic position consistent</span><CheckCircle2 size={16} /></div></div>
            {micError && <div className="error-message" role="alert">{micError}</div>}
            <button className="primary-button" onClick={enableMicrophone}>{micReady ? "Recheck microphone" : "Enable microphone"} <Mic size={17} /></button>
            <button className="text-button" onClick={() => setStep("consent")}><ArrowLeft size={15} /> Back</button>
            {micReady && <button className="secondary-button" onClick={() => { setPromptIndex(0); setStep("record"); }}>Continue to guided recording <ArrowRight size={16} /></button>}
          </div>}

          {step === "record" && <div className="panel record-panel">
            <div className="record-progress"><span>SEGMENT {promptIndex + 1} OF {prompts.length}</span><span>{completed} SAVED</span></div>
            <div className="progress-track"><span style={{ width: `${((promptIndex + (clipUrl ? 1 : 0)) / prompts.length) * 100}%` }} /></div>
            <div className="prompt-card"><div className="prompt-label">READ IN YOUR NATURAL VOICE</div><h3>{prompts[promptIndex].title}</h3><p className="prompt-text">“{prompts[promptIndex].text}”</p><div className="prompt-hint"><Sparkles size={15} /> {prompts[promptIndex].hint}</div></div>
            <div className="recorder-area">
              <div className={`waveform ${recording ? "recording" : ""}`}>{Array.from({ length: 32 }, (_, i) => <span key={i} style={{ height: `${18 + ((i * 19 + 11) % 37)}px` }} />)}</div>
              <div className="timer">{formatTime(elapsed)}</div>
              {recording ? <button className="record-button stop" onClick={stopRecording}><Pause size={19} fill="currentColor" /> Stop recording</button> : <button className="record-button" onClick={startRecording}><span className="record-dot" /> {clipUrl ? "Record again" : "Start recording"}</button>}
              <p className="record-helper">{recording ? "Recording… select stop when you are finished." : clipUrl ? "Segment captured. Listen back or record it again." : "Take a breath, then begin when you're ready."}</p>
            </div>
            {clipUrl && <div className="clip-review"><div className="clip-status"><CheckCircle2 size={17} /> Recording captured</div><div className="clip-actions"><button className="secondary-button compact" onClick={playClip}><Play size={15} /> Play</button><button className="icon-button" aria-label="Delete recording" onClick={removeClip}><Trash2 size={16} /></button></div></div>}
            <div className="record-footer"><button className="text-button" onClick={() => setStep("setup")}><ArrowLeft size={15} /> Back</button><button className="primary-button small" disabled={!clipUrl || recording} onClick={nextPrompt}>{promptIndex === prompts.length - 1 ? "Review session" : "Save & next segment"} <ArrowRight size={16} /></button></div>
            <audio ref={audioRef} hidden />
          </div>}

          {step === "review" && <div className="panel review-panel">
            <div className="review-success"><div><Check size={27} /></div><span>CAPTURE SESSION COMPLETE</span></div>
            <h3>Your recordings are ready for review.</h3>
            <p className="muted center">You captured {completed} of {prompts.length} guided segments. Browser signal checks run locally; server-side media inspection and provider processing have not run.</p>
            <div className="review-list">{prompts.map((prompt, index) => <div className="review-row" key={prompt.title}><div className="review-check">{clips[index] ? <Check size={15} /> : <MicOff size={15} />}</div><div className="review-meta"><strong>{prompt.title}</strong><span>{clips[index] ? "Captured locally" : "Not recorded"}</span>{qualityMetrics[index] && <span>Duration {qualityMetrics[index].durationSeconds.toFixed(1)}s · Peak {Number.isFinite(qualityMetrics[index].peakDbfs) ? qualityMetrics[index].peakDbfs.toFixed(1) + " dBFS" : "—"} · RMS {Number.isFinite(qualityMetrics[index].rmsDbfs) ? qualityMetrics[index].rmsDbfs.toFixed(1) + " dBFS" : "—"} · Silence {qualityMetrics[index].silencePercent.toFixed(1)}% · Clipping {qualityMetrics[index].clippingPercent.toFixed(3)}%</span>}{qualityMetrics[index] && getAudioQualityFindings(qualityMetrics[index]).map((finding, findingIndex) => <span className={finding.level === "warning" ? "quality-warning" : "quality-good"} key={findingIndex}>{finding.message}</span>)}</div>{clips[index] && <button className="text-button" onClick={() => { setPromptIndex(index); setStep("record"); }}>Review <ArrowRight size={14} /></button>}</div>)}</div>
            <div className="notice-box"><UploadCloud size={19} /><div><strong>Next: server-side media validation</strong><p>Uploaded objects receive size and metadata checks. Media decoding, checksum verification, and asynchronous QA are not connected yet.</p></div></div>
            {cognitoConfigured && <div className="upload-card">
              <div><strong>Secure audio upload</strong><p className="muted">Upload captured segments to your private S3 bucket using short-lived multipart URLs.</p></div>
              <label className="recovery-choice">
                <input type="checkbox" checked={recoveryEnabled} onChange={(event) => setRecoveryEnabled(event.target.checked)} disabled={uploadState === "uploading"} />
                <span><strong>Enable temporary upload recovery</strong><small>Keep a browser-local audio copy so an interrupted upload can resume after refresh. Copies are removed after successful upload or expire after 24 hours (purged when the app next opens). IndexedDB data is not separately encrypted; use only on a trusted device.</small></span>
              </label>
              {uploadState === "complete" && <div className="clip-status"><CheckCircle2 size={17} /> Upload complete</div>}
              {uploadState !== "complete" && <button className="secondary-button" disabled={!recordingSessionId || completed === 0 || uploadState === "uploading"} onClick={() => { void uploadSessionAudio(); }}>{uploadState === "uploading" ? "Uploading…" : "Upload captured audio"} <UploadCloud size={16} /></button>}
              {uploadState === "uploading" && <div className="upload-track"><span style={{ width: uploadProgress + "%" }} /></div>}
              {uploadState === "uploading" && <span className="upload-caption">{uploadProgress}% uploaded</span>}
              {uploadError && <div className="error-message" role="alert">{uploadError}</div>}
            </div>}
            <button className="secondary-button" onClick={exportSessionManifest}>Export session manifest <UploadCloud size={16} /></button>
            <button className="primary-button" onClick={() => { setPromptIndex(0); setStep("record"); }}>Back to recordings <ArrowLeft size={16} /></button>
            <button className="text-button" onClick={() => { Object.values(clips).forEach(URL.revokeObjectURL); setClips({}); setQualityMetrics({}); setAuthorized(false); setMicReady(false); streamRef.current?.getTracks().forEach((track) => track.stop()); streamRef.current = null; setStep("consent"); }}>Start a new session</button>
          </div>}

          <div className="workspace-foot"><span><ShieldCheck size={14} /> Consent-first capture</span><span>VoiceStudio Pro · Prototype 0.1</span></div>
        </section>
      </main>
      <div className="toast" role="status">{notice}</div>
    </div>
  );
}
