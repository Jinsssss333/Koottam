import { useCallback, useEffect, useRef, useState } from "react";

const readAloudNotice = "Please read this entry aloud.";
const muteStorageKey = "koottam.audio-muted";

export function useAudioPlayer() {
  const current = useRef(null);
  const [muted, setMuted] = useState(() => {
    try {
      return sessionStorage.getItem(muteStorageKey) === "true";
    } catch {
      return false;
    }
  });
  const mutedRef = useRef(muted);
  const [speaking, setSpeaking] = useState(false);
  const [audioNotice, setNotice] = useState("");
  const stop = useCallback(() => {
    const stopPlayback = current.current;
    current.current = null;
    stopPlayback?.();
    setSpeaking(false);
    setNotice("");
  }, []);
  const toggleMute = useCallback(() => {
    const next = !mutedRef.current;
    mutedRef.current = next;
    setMuted(next);
    if (next) stop();
    try {
      sessionStorage.setItem(muteStorageKey, String(next));
    } catch {
      // Muting still works while the app is open if storage is unavailable.
    }
  }, [stop]);
  const play = useCallback(
    async (text, base64) => {
      if (mutedRef.current) return;
      stop();
      const finish = (stopPlayback, notice = "") => {
        if (current.current !== stopPlayback) return;
        current.current = null;
        setSpeaking(false);
        setNotice(notice);
      };
      if (base64) {
        const audio = new Audio("data:audio/wav;base64," + base64);
        const pause = () => audio.pause();
        current.current = pause;
        audio.onended = () => finish(pause);
        audio.onerror = () =>
          finish(pause, "Audio could not play. Tap Read aloud to try again.");
        try {
          await audio.play();
          if (current.current === pause) setSpeaking(true);
        } catch {
          // The Read aloud click can start the same readback with a user gesture.
          finish(pause);
        }
        return;
      }
      const synthesis = window.speechSynthesis;
      if (!synthesis || !window.SpeechSynthesisUtterance) {
        setNotice(readAloudNotice);
        return;
      }
      const cancel = () => synthesis.cancel();
      current.current = cancel;
      try {
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.lang = "en-IN";
        utterance.rate = 0.95;
        const voices = synthesis.getVoices();
        utterance.voice =
          voices.find((v) => v.lang === "en-IN") ||
          voices.find((v) => v.lang.startsWith("en")) ||
          null;
        utterance.onend = () => finish(cancel);
        utterance.onerror = ({ error }) =>
          finish(
            cancel,
            error === "canceled" || error === "interrupted"
              ? ""
              : readAloudNotice,
          );
        setSpeaking(true);
        synthesis.speak(utterance);
      } catch {
        finish(cancel, readAloudNotice);
      }
    },
    [stop],
  );
  useEffect(() => stop, [stop]);
  return { play, stop, speaking, audioNotice, muted, toggleMute };
}
