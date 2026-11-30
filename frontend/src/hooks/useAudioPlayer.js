import { useCallback, useEffect, useRef, useState } from "react";
export function useAudioPlayer() {
  const current = useRef(null);
  const [speaking, setSpeaking] = useState(false);
  const [audioNotice, setNotice] = useState("");
  const stop = useCallback(() => {
    if (current.current) {
      current.current.pause();
      current.current = null;
    }
    window.speechSynthesis?.cancel();
    setSpeaking(false);
  }, []);
  const play = useCallback(
    async (text, base64) => {
      stop();
      setNotice("");
      if (base64) {
        const audio = new Audio(`data:audio/wav;base64,${base64}`);
        current.current = audio;
        audio.onended = () => setSpeaking(false);
        audio.onerror = () => {
          setSpeaking(false);
          setNotice("Audio could not play. Tap Read aloud to try again.");
        };
        try {
          await audio.play();
          setSpeaking(true);
          return;
        } catch {
          setNotice("Your browser paused audio. Tap Read aloud to play it.");
          return;
        }
      }
      if (!window.speechSynthesis) {
        setNotice(
          "Speech playback is unavailable in this browser. Please read the confirmation aloud.",
        );
        return;
      }
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = "en-IN";
      utterance.rate = 0.95;
      const voices = window.speechSynthesis.getVoices();
      utterance.voice =
        voices.find((v) => v.lang === "en-IN") ||
        voices.find((v) => v.lang.startsWith("en")) ||
        null;
      utterance.onend = () => setSpeaking(false);
      utterance.onerror = (e) => {
        setSpeaking(false);
        if (e.error !== "canceled" && e.error !== "interrupted")
          setNotice(
            "Speech playback is unavailable. Please read this entry aloud.",
          );
      };
      setSpeaking(true);
      window.speechSynthesis.speak(utterance);
    },
    [stop],
  );
  useEffect(() => stop, [stop]);
  return { play, stop, speaking, audioNotice };
}
