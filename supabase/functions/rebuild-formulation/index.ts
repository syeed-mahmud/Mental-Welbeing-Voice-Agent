// rebuild-formulation — rebuild the caller's aggregate case formulation
// right after they delete a session.
//
// The delete itself runs in the delete_session_cascade Postgres function,
// which also wipes every stored formulation version so nothing from the
// deleted session can reach the next call. This function then rebuilds the
// formulation from the caller's surviving session notes, so the next call
// starts with the full picture instead of the recent-notes fallback.
//
// It mirrors agents.persistence.rebuild_aggregate and
// agents.formulation.generate_aggregate_formulation in the Python agent.
// Prompts live in prompts.ts, generated from the Python source by
// voice support/scripts/gen_edge_prompts.py (a Python test fails on drift).
//
// Request:  POST with the caller's Supabase access token. No body.
// Response: 202 when a rebuild was started, 200 when nothing needed doing.
// The rebuild runs after the response via EdgeRuntime.waitUntil.
//
// Secrets: FORMULATION_API_KEY (required), FORMULATION_BASE_URL,
// FORMULATION_MODEL. SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are
// provided by the platform.

import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { createClient, type SupabaseClient } from "jsr:@supabase/supabase-js@2";
import { AGG_CHUNK, AGGREGATE_CHUNK_SYSTEM, AGGREGATE_SYSTEM } from "./prompts.ts";

const REBUILD_ATTEMPTS = 3;
const DEFAULT_MODEL = "gpt-4o";
const DEFAULT_BASE_URL = "https://api.openai.com/v1";

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};

type Person = { name?: string; relation?: string; notes?: string };
type Note = { id: string; summary: string; people: Person[] | null };

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...CORS, "Content-Type": "application/json" },
  });
}

// ── Mirrors of the pure Python helpers ──────────────────────────────────────

function formatNotes(notes: string[]): string {
  const lines: string[] = [];
  notes.forEach((n, i) => {
    const text = (n ?? "").trim();
    if (text) lines.push(`Session ${i + 1}: ${text}`);
  });
  return lines.length ? lines.join("\n\n") : "(no notes)";
}

function buildAggregatePrompt(notes: string[]): string {
  return (
    `PER-SESSION NOTES (${notes.length} sessions, oldest first):\n\n` +
    `${formatNotes(notes)}\n\n` +
    "Write the case formulation now. " +
    "Output only the formulation text, no preamble."
  );
}

function mergePeople(groups: (Person[] | null)[]): Person[] {
  const merged: Person[] = [];
  const byName = new Map<string, Person>();
  for (const group of groups) {
    for (const person of group ?? []) {
      const name = (person.name ?? "").trim();
      if (!name) continue;
      const key = name.toLowerCase();
      const existing = byName.get(key);
      if (!existing) {
        const entry = {
          name,
          relation: (person.relation ?? "").trim(),
          notes: (person.notes ?? "").trim(),
        };
        byName.set(key, entry);
        merged.push(entry);
        continue;
      }
      if (!existing.relation && person.relation) existing.relation = person.relation.trim();
      const newNotes = (person.notes ?? "").trim();
      if (newNotes && !(existing.notes ?? "").includes(newNotes)) {
        existing.notes = [existing.notes, newNotes].filter(Boolean).join("; ");
      }
    }
  }
  return merged;
}

// ── LLM ─────────────────────────────────────────────────────────────────────

async function chat(
  system: string,
  user: string,
  temperature: number,
  maxTokens: number,
): Promise<string | null> {
  const key = Deno.env.get("FORMULATION_API_KEY");
  if (!key) return null;
  const base = (Deno.env.get("FORMULATION_BASE_URL") || DEFAULT_BASE_URL).replace(/\/+$/, "");
  try {
    const r = await fetch(`${base}/chat/completions`, {
      method: "POST",
      headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
      body: JSON.stringify({
        model: Deno.env.get("FORMULATION_MODEL") || DEFAULT_MODEL,
        messages: [
          { role: "system", content: system },
          { role: "user", content: user },
        ],
        temperature,
        max_tokens: maxTokens,
      }),
    });
    if (!r.ok) {
      console.warn(`formulation chat call failed: HTTP ${r.status}`);
      return null;
    }
    const data = await r.json();
    const text = data?.choices?.[0]?.message?.content;
    return typeof text === "string" && text.trim() ? text.trim() : null;
  } catch (err) {
    console.warn("formulation chat call failed:", (err as Error).message);
    return null;
  }
}

async function generateAggregate(notesIn: string[]): Promise<string | null> {
  let level = notesIn.filter((n) => n && n.trim());
  if (!level.length) return null;
  while (level.length > AGG_CHUNK) {
    const chunks: string[][] = [];
    for (let i = 0; i < level.length; i += AGG_CHUNK) chunks.push(level.slice(i, i + AGG_CHUNK));
    const condensed = await Promise.all(
      chunks.map((c) => chat(AGGREGATE_CHUNK_SYSTEM, buildAggregatePrompt(c), 0.2, 700)),
    );
    if (condensed.some((p) => p === null)) return null;
    level = condensed as string[];
  }
  return chat(AGGREGATE_SYSTEM, buildAggregatePrompt(level), 0.3, 600);
}

// ── Rebuild (mirrors persistence.rebuild_aggregate) ─────────────────────────

async function rebuild(admin: SupabaseClient, userId: string): Promise<void> {
  for (let attempt = 1; attempt <= REBUILD_ATTEMPTS; attempt++) {
    const { data, error } = await admin
      .from("session_notes")
      .select("id, summary, people")
      .eq("user_id", userId)
      .order("created_at", { ascending: true });
    if (error) {
      console.error("listing session notes failed:", error.message);
      return;
    }
    const notes = (data ?? []) as Note[];

    let text: string | null = null;
    let people: Person[] = [];
    if (notes.length) {
      text = await generateAggregate(notes.map((n) => n.summary));
      if (!text) {
        console.warn(`rebuild produced no text (notes=${notes.length}); left for the agent to retry`);
        return;
      }
      people = mergePeople(notes.map((n) => n.people));
    }

    const { data: written, error: rpcError } = await admin.rpc("set_formulation_if_current", {
      p_user_id: userId,
      p_text: text,
      p_people: people,
      p_note_ids: notes.map((n) => n.id),
    });
    if (rpcError) {
      console.error("set_formulation_if_current failed:", rpcError.message);
      return;
    }
    if (written === true) {
      console.log(`aggregate formulation rebuilt (notes=${notes.length}, attempt=${attempt})`);
      return;
    }
    console.log(`note set changed mid-rebuild, retrying (attempt=${attempt})`);
  }
  console.warn(`rebuild gave up after ${REBUILD_ATTEMPTS} attempts`);
}

// ── Handler ─────────────────────────────────────────────────────────────────

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  if (req.method !== "POST") return json(405, { error: "method not allowed" });

  const token = (req.headers.get("Authorization") ?? "").replace(/^Bearer\s+/i, "");
  if (!token) return json(401, { error: "missing bearer token" });

  const admin = createClient(
    Deno.env.get("SUPABASE_URL")!,
    Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!,
    { auth: { persistSession: false } },
  );
  const { data: userData, error: userError } = await admin.auth.getUser(token);
  const userId = userData?.user?.id;
  if (userError || !userId) return json(401, { error: "invalid token" });

  if (!Deno.env.get("FORMULATION_API_KEY")) {
    console.error("FORMULATION_API_KEY not set");
    return json(503, { error: "rebuild not configured" });
  }

  // Only rebuild when the formulation is missing. A delete always wipes it,
  // so this is the post-delete case; otherwise there is nothing to do, and
  // repeated calls can't be used to run up LLM spend.
  const { count, error: countError } = await admin
    .from("case_formulations")
    .select("id", { count: "exact", head: true })
    .eq("user_id", userId);
  if (countError) return json(500, { error: "lookup failed" });
  if ((count ?? 0) > 0) return json(200, { status: "up_to_date" });

  EdgeRuntime.waitUntil(rebuild(admin, userId));
  return json(202, { status: "rebuilding" });
});
