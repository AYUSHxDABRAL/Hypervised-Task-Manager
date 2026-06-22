// settings.js - wires the settings page to /api/v1/settings
document.addEventListener("DOMContentLoaded", () => {
  const $ = id => document.getElementById(id);

  // fields
  const refreshRate = $("refreshRate");
  const maxVms = $("maxVms");
  const algorithm = $("algorithm");
  const timeQuantum = $("timeQuantum");
  const weights = $("weights");
  const burstSample = $("burstSample");
  const preemption = $("preemption");
  const migration = $("migration");
  const deadlockDetection = $("deadlockDetection");
  const deadlockInterval = $("deadlockInterval");
  const rndBtn = $("rndParamsBtn");
  const resetBtn = $("resetParamsBtn");
  const saveBtn = $("saveSettingsBtn");

  // default UI values (fallback)
  const defaults = {
    system: { refresh_rate: 5, max_vms: 12 },
    scheduling: {
      algorithm: "Round Robin",
      preemption: true,
      migration: true,
      parameters: { time_quantum_ms: 5, weights: [1], burst_sample: 1000 }
    },
    deadlock: { detection: true, detection_interval: 10, auto_resolve: false }
  };

  function toast(msg) {
    const t = document.createElement("div");
    t.className = "toast";
    t.innerText = msg;
    document.body.appendChild(t);
    setTimeout(()=> t.style.opacity = "1", 10);
    setTimeout(()=> t.remove(), 2400);
  }

  async function loadSettings() {
    try {
      const res = await fetch("/api/v1/settings");
      const s = await res.json();
      // populate UI
      refreshRate.value = s.system?.refresh_rate ?? defaults.system.refresh_rate;
      maxVms.value = s.system?.max_vms ?? defaults.system.max_vms;

      algorithm.value = s.scheduling?.algorithm ?? defaults.scheduling.algorithm;
      timeQuantum.value = s.scheduling?.parameters?.time_quantum_ms ?? defaults.scheduling.parameters.time_quantum_ms;
      weights.value = (s.scheduling?.parameters?.weights || defaults.scheduling.parameters.weights).join(",");
      burstSample.value = s.scheduling?.parameters?.burst_sample ?? defaults.scheduling.parameters.burst_sample;

      preemption.value = (s.scheduling?.preemption ?? defaults.scheduling.preemption) ? "true" : "false";
      migration.value = (s.scheduling?.migration ?? defaults.scheduling.migration) ? "true" : "false";

      deadlockDetection.value = (s.deadlock?.detection ?? defaults.deadlock.detection) ? "true" : "false";
      deadlockInterval.value = s.deadlock?.detection_interval ?? defaults.deadlock.detection_interval;

      toast("Settings loaded");
    } catch (e) {
      console.error(e);
      toast("Failed to load settings");
      // fill defaults
      refreshRate.value = defaults.system.refresh_rate;
      maxVms.value = defaults.system.max_vms;
      algorithm.value = defaults.scheduling.algorithm;
      timeQuantum.value = defaults.scheduling.parameters.time_quantum_ms;
      weights.value = defaults.scheduling.parameters.weights.join(",");
      burstSample.value = defaults.scheduling.parameters.burst_sample;
      preemption.value = defaults.scheduling.preemption ? "true":"false";
      migration.value = defaults.scheduling.migration ? "true":"false";
      deadlockDetection.value = defaults.deadlock.detection ? "true":"false";
      deadlockInterval.value = defaults.deadlock.detection_interval;
    }
  }

  function readForm() {
    return {
      system: {
        refresh_rate: Number(refreshRate.value || 5),
        max_vms: Number(maxVms.value || 12)
      },
      scheduling: {
        algorithm: algorithm.value,
        preemption: (preemption.value === "true"),
        migration: (migration.value === "true"),
        parameters: {
          time_quantum_ms: Number(timeQuantum.value || 5),
          weights: (weights.value || "1").split(",").map(s=>Number(s.trim()||1)),
          burst_sample: Number(burstSample.value || 1000)
        }
      },
      deadlock: {
        detection: (deadlockDetection.value === "true"),
        detection_interval: Number(deadlockInterval.value || 10)
      }
    };
  }

  async function saveSettings() {
    const payload = readForm();
    try {
      const res = await fetch("/api/v1/settings", {
        method: "POST",
        headers: {"Content-Type":"application/json"},
        body: JSON.stringify(payload)
      });
      const j = await res.json();
      toast("Settings saved");
    } catch (e) {
      console.error(e);
      toast("Failed to save");
    }
  }

  // randomize algorithm parameters sensibly
  function randomizeParams() {
    // quantum between 2 and 50ms
    timeQuantum.value = Math.floor(Math.random()*48)+2;
    // weights: 1..5, produce 3 weights default
    const w = [1+Math.floor(Math.random()*5), 1+Math.floor(Math.random()*5), 1+Math.floor(Math.random()*5)];
    weights.value = w.join(",");
    // burst sample 100..5000
    burstSample.value = Math.floor(Math.random()*4900)+100;
    toast("Parameters randomized");
  }

  function resetParams() {
    timeQuantum.value = defaults.scheduling.parameters.time_quantum_ms;
    weights.value = defaults.scheduling.parameters.weights.join(",");
    burstSample.value = defaults.scheduling.parameters.burst_sample;
    toast("Parameters reset");
  }

  // wiring
  rndBtn.addEventListener("click", randomizeParams);
  resetBtn.addEventListener("click", resetParams);
  saveBtn.addEventListener("click", saveSettings);

  loadSettings();
});
