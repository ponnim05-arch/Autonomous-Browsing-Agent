import { useState, useEffect, useRef } from "react";
import { flushSync } from "react-dom";
import { apiUrl, apiFetch, apiSocket, getApiToken } from "@/lib/api";
import { addNewItems } from "@/lib/items";
import { plainMessage } from "@/lib/text";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/status";
import { Navbar } from "@/components/Navbar";
import { Permission, type PermissionRequest } from "@/components/Permission";
import { UpdateNotification } from "@/components/UpdateNotification";
import { HomeView } from "@/views/HomeView";
import { AgentView, type RunOutcome } from "@/views/AgentView";
import { DashboardView } from "@/views/DashboardView";
import { InspectorView } from "@/views/InspectorView";
import { SettingsView } from "@/views/SettingsView";

/** Lets the task box grow into the browser window, where the browser supports it. */
function withTransition(update: () => void) {
  if (document.startViewTransition) document.startViewTransition(() => flushSync(update));
  else update();
}

export function App() {
  const [activeTab, setActiveTab] = useState("home");
  const [backendConnected, setBackendConnected] = useState(false);
  const [config, setConfig] = useState<any>(null);

  // Active run state
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [activeGoal, setActiveGoal] = useState<string>("");
  const [activeStrategy, setActiveStrategy] = useState<string>("plan_then_execute");
  const [agentStatus, setAgentStatus] = useState<"idle" | "running" | "completed" | "error">("idle");
  const [currentUrl, setCurrentUrl] = useState<string | null>(null);
  const [pageTitle, setPageTitle] = useState<string | null>(null);
  const [currentScreenshot, setCurrentScreenshot] = useState<string | null>(null);
  const [logs, setLogs] = useState<Array<{ type: string; message: string; timestamp?: string }>>([]);
  const [steps, setSteps] = useState<any[]>([]);
  const [currentStepIndex, setCurrentStepIndex] = useState<number>(0);
  const [totalSteps, setTotalSteps] = useState<number>(0);
  const [extractedItems, setExtractedItems] = useState<any[]>([]);
  const [outcome, setOutcome] = useState<RunOutcome | null>(null);
  // Where the task is done; unknown until the server has read it
  const [place, setPlace] = useState<"browser" | "computer" | null>(null);
  const [permission, setPermission] = useState<PermissionRequest | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  // True once the current run has ended, so a closed connection is expected
  const runOverRef = useRef(true);
  // Why the backend refuses this browser, if it does
  const [accessProblem, setAccessProblem] = useState<string | null>(null);

  // When the app window closes/reloads, tell the backend to stop all agents,
  // cancel active tasks and close browser sessions. sendBeacon survives page
  // unload; fetch keepalive is the fallback (e.g. Firefox tab close).
  useEffect(() => {
    const shutdownBeacon = () => {
      try {
        const url = apiUrl("/api/shutdown");
        // A beacon cannot carry the access token
        if (navigator.sendBeacon && !getApiToken()) {
          navigator.sendBeacon(url, new Blob(["{}"], { type: "application/json" }));
        } else {
          apiFetch("/api/shutdown", { method: "POST", keepalive: true }).catch(() => {});
        }
      } catch {
        /* best-effort */
      }
    };
    window.addEventListener("pagehide", shutdownBeacon);
    return () => {
      window.removeEventListener("pagehide", shutdownBeacon);
      shutdownBeacon();
    };
  }, []);

  // Check backend health & fetch config. The app ALWAYS opens as a fresh
  // session: no previous run is restored, no task auto-executes. Stale runs
  // are cancelled by the backend's startup cleanup.
  useEffect(() => {
    checkHealth();
    try {
      sessionStorage.clear();
    } catch {
      /* storage unavailable */
    }
    const interval = setInterval(checkHealth, 10000);
    return () => clearInterval(interval);
  }, []);

  const checkHealth = async (refreshConfig = false) => {
    try {
      const res = await apiFetch("/api/health");
      if (res.ok) {
        setBackendConnected(true);
        if (!config || refreshConfig) {
          const cfgRes = await apiFetch("/api/config");
          if (cfgRes.ok) {
            const data = await cfgRes.json();
            setConfig(data);
            setAccessProblem(null);
          } else if ([401, 403, 503].includes(cfgRes.status)) {
            const refusal = await cfgRes.json().catch(() => ({}));
            setAccessProblem(refusal.detail || "The backend refused this browser.");
          }
        }
      } else {
        setBackendConnected(false);
      }
    } catch {
      setBackendConnected(false);
    }
  };

  const handleStartRun = async (params: {
    goal: string;
    strategy: string;
    model: string;
    browser_mode: string;
    plan?: any;
  }) => {
    withTransition(() => {
      setActiveGoal(params.goal);
      setActiveStrategy(params.strategy);
      setAgentStatus("running");
      setOutcome(null);
      setLogs([{ type: "info", message: "Task sent to the agent." }]);
      setSteps(params.plan?.steps || []);
      setCurrentStepIndex(0);
      setTotalSteps(params.plan?.steps?.length || 0);
      setCurrentScreenshot(null);
      setCurrentUrl(null);
      setPageTitle(null);
      setExtractedItems([]);
      setPlace(null);
      setPermission(null);
      setActiveTab("agent");
    });

    try {
      const res = await apiFetch("/api/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(params),
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "The server did not accept the task.");
      }

      const { run_id } = await res.json();
      setActiveRunId(run_id);
      runOverRef.current = false;
      connectWebSocket(run_id);
    } catch (err: any) {
      setAgentStatus("error");
      setOutcome({ status: "failed", message: `The run could not start. ${err.message}` });
      setLogs((prev) => [...prev, { type: "error", message: `The run could not start. ${err.message}` }]);
    }
  };

  const connectWebSocket = (runId: string, reconnecting = false) => {
    if (wsRef.current) {
      wsRef.current.close();
    }

    const ws = apiSocket(`/ws/agent/${runId}`);
    wsRef.current = ws;

    ws.onopen = () => {
      setLogs((prev) => [...prev, { type: "info", message: "Connected to the live view." }]);
    };

    ws.onmessage = (event) => {
      try {
        const message = JSON.parse(event.data);
        const { type, data } = message;

        if (type === "status") {
          setLogs((prev) => [...prev, { type: "info", message: plainMessage(data.message || "") }]);
        } else if (type === "plan_ready") {
          const recSteps = data.steps || [];
          const total = data.total_steps || recSteps.length || 0;
          setSteps(recSteps);
          setTotalSteps(total);
          setPlace(data.place ?? "browser");
          setLogs((prev) => [
            ...prev,
            { type: "info", message: `Plan ready: ${total} ${total === 1 ? "step" : "steps"}.` },
          ]);
        } else if (type === "step_start") {
          const idx = data.step_index ?? 0;
          setCurrentStepIndex(idx);
          if (data.total_steps) {
            setTotalSteps((prev) => (prev > 0 ? prev : data.total_steps));
          }
          setSteps((prev) => {
            if (prev.length === 0 && data.total_steps) {
              return Array.from({ length: data.total_steps }, (_, sIdx) => ({
                action: sIdx === idx ? data.action : "action",
                description: sIdx === idx ? (data.description || `${data.action} ${data.selector || data.value || ""}`) : `Step ${sIdx + 1}`,
                selector: sIdx === idx ? data.selector : undefined,
                value: sIdx === idx ? data.value : undefined,
              }));
            }
            return prev;
          });
          const desc = data.description || `${data.action || ""} ${data.selector || data.value || ""}`.trim();
          setLogs((prev) => [
            ...prev,
            { type: "step", message: `Step ${idx + 1}: ${desc}` },
          ]);
        } else if (type === "step_completed") {
          if (data.url) setCurrentUrl(data.url);
          if (data.title) setPageTitle(data.title);
          if (data.screenshot_base64) {
            setCurrentScreenshot(data.screenshot_base64);
          } else if (data.screenshot) {
            // Add cache buster
            setCurrentScreenshot(`${data.screenshot}?t=${Date.now()}`);
          }
          if (data.extracted_items && data.extracted_items.length > 0) {
            setExtractedItems((prev) => addNewItems(prev, data.extracted_items));
          }
          if (data.error) {
            setLogs((prev) => [
              ...prev,
              { type: "error", message: `Step ${data.step_index + 1} had a problem: ${data.error}` },
            ]);
          }
        } else if (type === "browser_event") {
          setLogs((prev) => [...prev, { type: "info", message: plainMessage(data.message || "") }]);
          if (data.url) setCurrentUrl(data.url);
        } else if (type === "viewport_frame" || type === "viewport_update" || type === "screenshot_stream") {
          if (data.url) setCurrentUrl(data.url);
          if (data.title) setPageTitle(data.title);
          if (data.frame || data.data) {
            setCurrentScreenshot(data.frame || data.data);
          } else if (data.screenshot_base64) {
            setCurrentScreenshot(data.screenshot_base64);
          } else if (data.screenshot) {
            setCurrentScreenshot(`${data.screenshot}?t=${Date.now()}`);
          }
        } else if (type === "confirm_request") {
          setPermission({ id: data.id, question: data.question });
        } else if (type === "confirm_closed") {
          setPermission((open) => (open?.id === data.id ? null : open));
        } else if (type === "run_cleared" && data.lost) {
          runOverRef.current = true;
          setPermission(null);
          const message = "The server restarted during this task, so the task was lost. Run it again.";
          setAgentStatus("error");
          setOutcome({ status: "failed", message });
          setLogs((prev) => [...prev, { type: "error", message }]);
        } else if (type === "run_cleared") {
          runOverRef.current = true;
          resetRunState();
          if (wsRef.current) {
            wsRef.current.close();
            wsRef.current = null;
          }
        } else if (type === "run_finished") {
          runOverRef.current = true;
          setPermission(null);
          if (data.total_steps) {
            setTotalSteps(data.total_steps);
            setCurrentStepIndex(data.total_steps);
          }
          if (data.steps && data.steps.length > 0) {
            setSteps(data.steps);
          }
          if (data.final_url) setCurrentUrl(data.final_url);
          if (data.final_title) setPageTitle(data.final_title);
          if (data.final_screenshot_base64) {
            setCurrentScreenshot(data.final_screenshot_base64);
          } else if (data.final_screenshot) {
            setCurrentScreenshot(`${data.final_screenshot}?t=${Date.now()}`);
          }

          const succeeded = data.status === "success";
          const message = plainMessage(
            data.message || (succeeded ? "The task is done." : "The run ended before the task was done.")
          );
          setAgentStatus(succeeded ? "completed" : "error");
          setOutcome({ status: data.status, message, answer: data.answer });
          setLogs((prev) => [...prev, { type: succeeded ? "info" : "error", message }]);
        }
      } catch (err) {
        console.error("Error parsing WS message:", err);
      }
    };

    ws.onclose = () => {
      // Replaced, cleared, or nothing left to wait for
      if (wsRef.current !== ws || runOverRef.current) return;
      if (!reconnecting) {
        setLogs((prev) => [...prev, { type: "error", message: "Lost the connection to the server. Reconnecting." }]);
      }
      setTimeout(() => {
        if (wsRef.current === ws && !runOverRef.current) connectWebSocket(runId, true);
      }, 3000);
    };
  };

  const handleStopRun = async () => {
    if (!activeRunId) return;
    try {
      await apiFetch(`/api/stop/${activeRunId}`, { method: "POST" });
      runOverRef.current = true;
      setAgentStatus("idle");
      setOutcome({ status: "cancelled", message: "You stopped this run." });
      setLogs((prev) => [...prev, { type: "info", message: "You stopped this run." }]);
    } catch (e) {
      console.error(e);
    }
  };

  const handleSendInteraction = (interaction: any) => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ action: "interact", ...interaction }));
    }
  };

  const answerPermission = (allowed: boolean) => {
    if (permission && wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ action: "confirm", id: permission.id, allowed }));
    }
    setPermission(null);
  };

  const resetRunState = () => {
    setPlace(null);
    setPermission(null);
    setActiveRunId(null);
    setActiveGoal("");
    setActiveStrategy("plan_then_execute");
    setAgentStatus("idle");
    setCurrentUrl(null);
    setPageTitle(null);
    setCurrentScreenshot(null);
    setLogs([]);
    setSteps([]);
    setCurrentStepIndex(0);
    setTotalSteps(0);
    setExtractedItems([]);
    setOutcome(null);
  };

  const handleClearRun = async () => {
    const runId = activeRunId;
    resetRunState();
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
    if (runId) {
      try {
        await apiFetch(`/api/runs/${runId}/clear`, { method: "POST" });
      } catch (e) {
        console.debug("Could not notify backend of run clear:", e);
      }
    }
    // Stay here and show the empty state
    setActiveTab("agent");
  };

  return (
    <div className="min-h-dvh">
      <Navbar
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        agentStatus={agentStatus}
        backendConnected={backendConnected}
        config={config}
      />

      <UpdateNotification />

      {permission && <Permission key={permission.id} request={permission} onAnswer={answerPermission} />}

      {accessProblem && activeTab !== "settings" && (
        <div className="mx-auto max-w-6xl px-4 pt-4 sm:px-6">
          <Notice
            tone="warn"
            action={
              <Button variant="secondary" size="sm" onClick={() => setActiveTab("settings")}>
                Open settings
              </Button>
            }
          >
            {accessProblem}
          </Notice>
        </div>
      )}

      <main className="pb-28 md:pb-16">
        {activeTab === "home" && (
          <HomeView onStartRun={handleStartRun} config={config} />
        )}
        {activeTab === "agent" && (
          <AgentView
            runId={activeRunId}
            goal={activeGoal}
            strategy={activeStrategy}
            status={agentStatus}
            currentUrl={currentUrl}
            pageTitle={pageTitle}
            currentScreenshot={currentScreenshot}
            logs={logs}
            steps={steps}
            currentStepIndex={currentStepIndex}
            totalSteps={totalSteps}
            extractedItems={extractedItems}
            outcome={outcome}
            place={place}
            onStopRun={handleStopRun}
            onClearRun={handleClearRun}
            onNavigateHome={() => setActiveTab("home")}
            onSendInteraction={handleSendInteraction}
          />
        )}
        {activeTab === "dashboard" && <DashboardView />}
        {activeTab === "inspector" && <InspectorView />}
        {activeTab === "settings" && <SettingsView onTokenSaved={() => checkHealth(true)} />}
      </main>
    </div>
  );
}

export default App;
