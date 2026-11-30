import { useEffect, useState } from "react";
import { request } from "./api";
import App from "./App";
import Overview from "./components/Overview";

function currentScreen() {
  return {
    meeting: /^\/meeting\/?$/.test(window.location.pathname),
    startOnEntry: false,
  };
}

function OverviewScreen({ onEnter }) {
  const [rules, setRules] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    request("/rules", { signal: controller.signal })
      .then(setRules)
      .catch(() => {
        // The overview stays readable when live presets are unavailable.
      });
    return () => controller.abort();
  }, []);
  return (
    <Overview
      rules={rules}
      onEnter={onEnter}
      sourceUrl="https://www.kudumbashree.org/pages/518"
    />
  );
}

export default function AppRouter() {
  const [screen, setScreen] = useState(currentScreen);
  useEffect(() => {
    const sync = () => setScreen(currentScreen());
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);
  useEffect(() => {
    document.title = screen.meeting
      ? "Weekly meeting · Koottam"
      : "Koottam · Weekly meeting register";
  }, [screen.meeting]);

  function navigate(event, meeting) {
    if (
      event.button !== 0 ||
      event.ctrlKey ||
      event.metaKey ||
      event.shiftKey ||
      event.altKey
    )
      return;
    event.preventDefault();
    window.history.pushState(null, "", meeting ? "/meeting" : "/");
    setScreen({ meeting, startOnEntry: meeting });
    window.scrollTo(0, 0);
  }
  return screen.meeting ? (
    <App
      startOnEntry={screen.startOnEntry}
      onOverview={(e) => navigate(e, false)}
    />
  ) : (
    <OverviewScreen onEnter={(e) => navigate(e, true)} />
  );
}
