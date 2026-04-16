import { parentPort, workerData } from "node:worker_threads";

const workerId: string = workerData?.workerId ?? "worker-unknown";

parentPort?.postMessage({ type: "worker_started", workerId });

const heartbeat = setInterval(() => {
  parentPort?.postMessage({ type: "worker_heartbeat", workerId, ts: Date.now() });
}, 15000);

parentPort?.on("message", (msg: any) => {
  if (msg?.type === "shutdown") {
    clearInterval(heartbeat);
    process.exit(0);
  }
});
