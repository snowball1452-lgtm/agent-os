import type { NatsConnection } from "nats";
import { StringCodec } from "nats";
import type WebSocket from "ws";

const sc = StringCodec();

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
}

function sendFaceState(face: WebSocket | null, state: { expression: string; label: string; health: number }) {
  if (face && face.readyState === 1) face.send(JSON.stringify({ type: "face_state", ...state }));
}
