// Backend base URL: VITE_API_URL in production (Vercel), /api proxy in local dev.
const API_BASE = import.meta.env.VITE_API_URL || "/api";

export async function sendChat(message, userId = "demo-user", conversationId = null) {
  const res = await fetch(`${API_BASE}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, user_id: userId, conversation_id: conversationId }),
  });
  if (!res.ok) throw new Error(`Chat request failed (${res.status})`);
  return res.json();
}

export async function fetchHealth() {
  const res = await fetch(`${API_BASE}/health`);
  if (!res.ok) throw new Error("health check failed");
  return res.json();
}
