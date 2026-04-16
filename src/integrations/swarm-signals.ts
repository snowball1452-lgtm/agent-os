import type { NatsConnection } from "nats";
import { StringCodec, connect } from "nats";
import type WebSocket from "ws";

const sc = StringCodec();
let activeConnection: NatsConnection | null = null;

export async function initSwarmSignals(natsUrl: string, getFace: () => WebSocket | null = () => null): Promise<NatsConnection> {
  if (activeConnection) return activeConnection;
  const nc = await connect({ servers: natsUrl, timeout: 1500 });
  setupSignalBridge(nc, getFace);
  activeConnection = nc;
  return nc;
}

export async function shutdownSwarmSignals(): Promise<void> {
  if (!activeConnection) return;
  await activeConnection.close();
  activeConnection = null;
}

export function setupSignalBridge(nc: NatsConnection, getFace: () => WebSocket | null) {
  const artifactSub = nc.subscribe("artifact.*.complete");
  (async () => {
    for await (const msg of artifactSub) {
      const artifact = JSON.parse(sc.decode(msg.data));
      sendFaceState(getFace(), { expression: "working", label: `Completed: ${artifact.taskId}`, health: -1 });
    }
  })();

  const signalSub = nc.subscribe("SIGNALS.*");
  (async () => {
    for await (const msg of signalSub) {
      const signal = JSON.parse(sc.decode(msg.data));
      const expression = signal.type === "hot" ? "excited" : "working";
      sendFaceState(getFace(), { expression, label: `Discovery: ${signal.tag}`, health: -1 });
    }
  })();

  const healthSub = nc.subscribe("health.score");
  (async () => {
    for await (const msg of healthSub) {
      const data = JSON.parse(sc.decode(msg.data));
      const score = Number(data.score ?? -1);
      const expression = score >= 70 ? "idle" : score >= 40 ? "concern" : "error";
      sendFaceState(getFace(), { expression, label: `System health: ${score}%`, health: score });
    }
  })();
}

function sendFaceState(face: WebSocket | null, state: { expression: string; label: string; health: number }) {
  if (face && face.readyState === 1) face.send(JSON.stringify({ type: "face_state", ...state }));
}
