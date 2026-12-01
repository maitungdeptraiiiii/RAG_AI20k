import { test } from "node:test";
import assert from "node:assert/strict";
import { fetchMe, logout, storageKey, loginUrl } from "./auth";

async function withFetch(fake: typeof fetch, run: () => Promise<void>) {
  const original = globalThis.fetch;
  globalThis.fetch = fake;
  try {
    await run();
  } finally {
    globalThis.fetch = original;
  }
}

test("fetchMe returns the signed-in user on 200", async () => {
  await withFetch(
    (async (path: string) => {
      assert.equal(path, "/api/auth/me");
      return new Response(JSON.stringify({ username: "nguoi-dung", role: "user" }));
    }) as unknown as typeof fetch,
    async () => {
      assert.deepEqual(await fetchMe(), { username: "nguoi-dung", role: "user" });
    },
  );
});

test("fetchMe returns null on 401", async () => {
  await withFetch(
    (async () => new Response(JSON.stringify({ error: "Chưa đăng nhập" }), { status: 401 })) as unknown as typeof fetch,
    async () => {
      assert.equal(await fetchMe(), null);
    },
  );
});

test("fetchMe throws on other errors instead of pretending to be signed out", async () => {
  await withFetch(
    (async () => new Response("{}", { status: 500 })) as unknown as typeof fetch,
    async () => {
      await assert.rejects(fetchMe(), /500/);
    },
  );
});

test("logout posts to /api/auth/logout", async () => {
  const calls: Array<[string, RequestInit | undefined]> = [];
  await withFetch(
    (async (path: string, init?: RequestInit) => {
      calls.push([path, init]);
      return new Response("{}");
    }) as unknown as typeof fetch,
    async () => {
      await logout();
    },
  );
  assert.equal(calls.length, 1);
  assert.equal(calls[0][0], "/api/auth/logout");
  assert.equal(calls[0][1]?.method, "POST");
});

test("storageKey prefixes the base key with the username", () => {
  assert.equal(storageKey("w05.filter", "nguoi-dung"), "w05.filter:nguoi-dung");
});

test("loginUrl keeps the current path as next", () => {
  assert.equal(loginUrl("/contract-studio/", "?contract=a b"), "/login?next=" + encodeURIComponent("/contract-studio/?contract=a b"));
});
