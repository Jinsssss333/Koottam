import { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  Mic,
  Square,
  LoaderCircle,
  AudioLines,
  X,
} from "lucide-react";
const samples = [
  "Leela, 200 deposit, 10 absent fine",
  "Beena, 5000 loan, 10 months",
  "Suma, 50 trip fund",
  "Radha, 500 loan return, remark paid late",
];
const shortSamples = [
  "Leela · ₹200 + fine",
  "Beena · ₹5,000 loan",
  "Suma · ₹50 trip fund",
  "Radha · ₹500 repayment",
];
export default function VoiceRecorder({
  active,
  busy,
  live,
  draft,
  onSubmit,
  onRecording,
  onError,
  transcript,
  retryToken,
}) {
  const [text, setText] = useState("");
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [level, setLevel] = useState(0);
  const [interim, setInterim] = useState("");
  const resources = useRef({});
  const generation = useRef(0);
  const input = useRef(null);
  const callbacks = useRef({ onSubmit, onRecording, onError });
  callbacks.current = { onSubmit, onRecording, onError };
  function cleanup() {
    const r = resources.current;
    clearInterval(r.timer);
    r.stream?.getTracks().forEach((t) => t.stop());
    if (r.context && r.context.state !== "closed")
      r.context.close().catch(() => {});
  }
  function stop(discard = false) {
    const r = resources.current;
    r.discard = discard;
    if (r.recorder?.state === "recording") r.recorder.stop();
    if (r.recognition) {
      if (discard) r.recognition.abort();
      else r.recognition.stop();
    }
    cleanup();
    setRecording(false);
    setLevel(0);
    callbacks.current.onRecording(false);
  }
  useEffect(
    () => () => {
      generation.current++;
      const r = resources.current;
      r.discard = true;
      r.recognition?.abort();
      if (r.recorder?.state === "recording") r.recorder.stop();
      cleanup();
    },
    [],
  );
  useEffect(() => {
    if (retryToken) input.current?.focus();
  }, [retryToken]);
  async function start() {
    callbacks.current.onRecording(true);
    setInterim("");
    setSeconds(0);
    const id = ++generation.current;
    resources.current = { discard: false };
    const r = resources.current;
    try {
      const Recognition =
        window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!live) {
        if (!Recognition)
          throw new Error(
            "This browser has no speech recognition in keyless mode. Use a sample or type the entry below.",
          );
        const recognition = new Recognition();
        r.recognition = recognition;
        recognition.lang = "ml-IN";
        recognition.continuous = true;
        recognition.interimResults = true;
        let final = "";
        let heardAt = Date.now();
        recognition.onresult = (event) => {
          let partial = "";
          for (let i = event.resultIndex; i < event.results.length; i++) {
            if (event.results[i].isFinal)
              final += `${event.results[i][0].transcript} `;
            else partial += event.results[i][0].transcript;
          }
          r.text = `${final}${partial}`.trim();
          setInterim(r.text);
          heardAt = Date.now();
        };
        recognition.onerror = (e) => {
          r.discard = true;
          callbacks.current.onError(
            e.error === "not-allowed"
              ? "Microphone access was denied. Allow it in your browser or type an entry."
              : "Speech recognition is unavailable. Please use the text field.",
          );
        };
        recognition.onend = () => {
          cleanup();
          setRecording(false);
          callbacks.current.onRecording(false);
          if (!r.discard && id === generation.current) {
            if (r.text) callbacks.current.onSubmit({ text: r.text });
            else
              callbacks.current.onError(
                "No speech was captured. Try again or type the entry.",
              );
          }
        };
        recognition.start();
        setRecording(true);
        const began = Date.now();
        r.timer = setInterval(() => {
          setSeconds(Math.floor((Date.now() - began) / 1000));
          if (
            (r.text && Date.now() - heardAt > 2000) ||
            Date.now() - began > 28000
          )
            stop();
        }, 100);
        return;
      }
      if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder)
        throw new Error(
          "Microphone recording needs localhost or HTTPS and a supported browser. You can still type an entry.",
        );
      r.stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      });
      if (id !== generation.current) {
        r.stream.getTracks().forEach((t) => t.stop());
        return;
      }
      const mime = [
        "audio/webm;codecs=opus",
        "audio/mp4",
        "audio/ogg;codecs=opus",
      ].find((t) => MediaRecorder.isTypeSupported(t));
      r.recorder = new MediaRecorder(
        r.stream,
        mime ? { mimeType: mime } : undefined,
      );
      const chunks = [];
      r.recorder.ondataavailable = (e) => {
        if (e.data.size) chunks.push(e.data);
      };
      r.recorder.onstop = () => {
        cleanup();
        if (!r.discard && id === generation.current) {
          const audio = new Blob(chunks, { type: r.recorder.mimeType });
          if (audio.size) callbacks.current.onSubmit({ audio });
          else
            callbacks.current.onError(
              "No audio was captured. Please try again.",
            );
        }
      };
      r.recorder.onerror = () => {
        stop(true);
        callbacks.current.onError(
          "Recording stopped unexpectedly. Please try again.",
        );
      };
      const AudioContext = window.AudioContext || window.webkitAudioContext;
      r.context = new AudioContext();
      await r.context.resume();
      const analyser = r.context.createAnalyser();
      analyser.fftSize = 2048;
      r.context.createMediaStreamSource(r.stream).connect(analyser);
      const buffer = new Uint8Array(analyser.fftSize);
      const began = Date.now();
      let lastSound = began;
      let heard = false;
      r.recorder.start();
      setRecording(true);
      r.timer = setInterval(() => {
        analyser.getByteTimeDomainData(buffer);
        const rms = Math.sqrt(
          buffer.reduce((n, v) => n + ((v - 128) / 128) ** 2, 0) /
            buffer.length,
        );
        setLevel(Math.min(1, rms * 9));
        setSeconds(Math.floor((Date.now() - began) / 1000));
        if (rms > 0.018) {
          lastSound = Date.now();
          heard = true;
        }
        if (
          (heard && Date.now() - lastSound > 2000) ||
          (!heard && Date.now() - began > 6000) ||
          Date.now() - began > 28000
        )
          stop();
      }, 100);
    } catch (error) {
      cleanup();
      setRecording(false);
      callbacks.current.onRecording(false);
      callbacks.current.onError(
        error.name === "NotAllowedError"
          ? "Microphone access was denied. Allow it in your browser or type an entry."
          : error.message,
      );
    }
  }
  return (
    <section
      className={`voice-panel ${recording ? "is-recording" : ""}`}
      aria-label="Voice entry"
    >
      <div className="section-line">
        <span className="eyebrow">
          {draft ? "MAKE IT RIGHT" : "SPEAK. REVIEW. CONFIRM."}
        </span>
        <span className="language">മലയാളം + English</span>
      </div>
      <h2>
        {recording
          ? "We’re listening."
          : busy
            ? "Putting it into words…"
            : draft
              ? "A correction? Just say it."
              : "Your voice does the work."}
      </h2>
      <p className="voice-description">
        {recording
          ? "Tap to finish, or pause for 2 seconds."
          : draft
            ? "Try “change amount to 300” or “sheri”."
            : "Say a name, an amount, and what it’s for."}
      </p>
      <div className="mic-stage">
        <div className="wave" aria-hidden="true">
          {Array.from({ length: 7 }, (_, i) => (
            <i
              key={i}
              style={{
                height: `${5 + (recording ? level * 60 : 0) * (1 - Math.abs(i - 3) / 5)}px`,
              }}
            />
          ))}
        </div>
        <button
          className={`mic-button ${recording ? "recording" : ""}`}
          disabled={!active || (busy && !recording)}
          onClick={() => (recording ? stop() : start())}
          aria-label={recording ? "Stop recording" : "Start recording"}
        >
          {recording ? (
            <Square size={25} fill="currentColor" />
          ) : busy ? (
            <LoaderCircle size={31} className="spin" />
          ) : (
            <Mic size={31} strokeWidth={1.6} />
          )}
        </button>
        <div className="wave" aria-hidden="true">
          {Array.from({ length: 7 }, (_, i) => (
            <i
              key={i}
              style={{
                height: `${5 + (recording ? level * 60 : 0) * (1 - Math.abs(i - 3) / 5)}px`,
              }}
            />
          ))}
        </div>
      </div>
      <div className="mic-caption">
        {recording ? (
          <>
            <span className="record-dot" />
            {seconds.toString().padStart(2, "0")}s{" "}
            <button onClick={() => stop(true)} className="text-button">
              <X size={12} /> Discard recording
            </button>
          </>
        ) : !active ? (
          "Start a meeting to add an entry"
        ) : (
          "TAP TO TALK"
        )}
      </div>
      {(interim || transcript) && (
        <div className="transcript" aria-live="polite">
          <AudioLines size={16} />
          <span>“{recording ? interim || "Listening…" : transcript}”</span>
        </div>
      )}
      <form
        className="text-entry"
        onSubmit={(e) => {
          e.preventDefault();
          if (text.trim() && active && !busy) {
            onSubmit({ text: text.trim() });
            setText("");
          }
        }}
      >
        <input
          ref={input}
          aria-label="Type an entry"
          maxLength={5000}
          disabled={!active || busy}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={draft ? "Type a correction…" : "Or type an entry here…"}
        />
        <button
          type="submit"
          aria-label="Send entry"
          disabled={!active || busy || !text.trim()}
        >
          <ArrowUp size={21} />
        </button>
      </form>
      {!draft && (
        <>
          <div className="sample-label">A LITTLE HELP TO GET STARTED</div>
          <div className="sample-grid">
            {samples.map((phrase, i) => (
              <button
                key={phrase}
                disabled={!active || busy}
                onClick={() => onSubmit({ text: phrase })}
              >
                {shortSamples[i]}
                <span>↗</span>
              </button>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
