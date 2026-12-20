const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "dashboard.js"), "utf8");

function loadDashboard() {
  const makeEl = () => ({
    value: "",
    textContent: "",
    disabled: false,
    dataset: {},
    className: "",
    style: {},
    append() {},
    addEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
    close() {},
  });
  const elements = new Map();
  const document = {
    hidden: true,
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, makeEl());
      return elements.get(id);
    },
    createElement: () => makeEl(),
    querySelectorAll: () => [],
    addEventListener() {},
  };
  const context = vm.createContext({
    window: {},
    document,
    fetch: () => new Promise(() => {}),
    AbortSignal: {timeout: () => ({})},
    setInterval: () => 0,
    clearInterval() {},
    setTimeout: () => 0,
    clearTimeout() {},
    console,
  });
  vm.runInContext(source, context);
  return context;
}

test("NGO QUYEN and VIFISH 24 missing-source errors classify as unknown, not failed", () => {
  const ctx = loadDashboard();
  const cases = [
    {name: "NGO QUYEN", latest_attempt_status: "error", last_fetch_failed: true, latest_attempt_error: "timeout: khong co dau tau duy nhat theo shipid"},
    {name: "NGO QUYEN", latest_attempt_status: "error", last_fetch_failed: true, latest_attempt_error: "khong co dau tau tren ban do"},
    {name: "VIFISH 24", latest_attempt_status: "error", last_fetch_failed: true, latest_attempt_error: "chua co shipid"},
  ];
  for (const vessel of cases) {
    assert.equal(ctx.hasAttemptFailure(vessel), true);
    assert.equal(ctx.isSourceMissingError(vessel.latest_attempt_error), true);
    assert.equal(ctx.isSourceMissing(vessel), true);
    assert.equal(ctx.isFetchFailed(vessel), false);
    assert.equal(ctx.vesselBucket(vessel), "unknown");
  }
});

test("all MarineTraffic-missing errors classify as unknown", () => {
  const ctx = loadDashboard();
  const missingErrors = [
    "Khong tim thay tren MarineTraffic",
    "No Records Found",
    "Vessel is Out-of-Range",
    "dau tau bi an",
    "dau tau ngoai vung ban do",
    "sai MMSI tren ban do",
    "sai shipid tren ban do",
    "toa do khong hop le",
  ];
  for (const err of missingErrors) {
    const vessel = {latest_attempt_status: "error", last_fetch_failed: true, latest_attempt_error: err};
    assert.equal(ctx.isSourceMissingError(err), true, err);
    assert.equal(ctx.isSourceMissing(vessel), true, err);
    assert.equal(ctx.isFetchFailed(vessel), false, err);
    assert.equal(ctx.vesselBucket(vessel), "unknown", err);
  }
});

test("system and transport errors classify as failed, not unknown", () => {
  const ctx = loadDashboard();
  const systemErrors = [
    "timeout load 15000ms",
    "blocked",
    "dung do bi chan",
    "tab da dong",
    "da dung boi nguoi dung",
    "timeout: dau tau chua on dinh",
    "loi khong ro",
  ];
  for (const err of systemErrors) {
    const vessel = {latest_attempt_status: "error", last_fetch_failed: true, latest_attempt_error: err};
    assert.equal(ctx.hasAttemptFailure(vessel), true, err);
    assert.equal(ctx.isSourceMissingError(err), false, err);
    assert.equal(ctx.isSourceMissing(vessel), false, err);
    assert.equal(ctx.isFetchFailed(vessel), true, err);
    assert.equal(ctx.vesselBucket(vessel), "failed", err);
  }
});

test("vesselBucket partitions mixed vessels disjointly so bucket counts sum to total", () => {
  const ctx = loadDashboard();
  const now = Date.now();
  const vessels = [
    // Fresh epoch AND chua co shipid -> ONLY unknown
    {ais_position_epoch_ms: now - 5 * 60000, latest_attempt_status: "error", last_fetch_failed: true, latest_attempt_error: "chua co shipid"},
    // Null epoch AND blocked -> ONLY failed
    {ais_position_epoch_ms: null, latest_attempt_status: "error", last_fetch_failed: true, latest_attempt_error: "blocked"},
    // Fresh ok -> fresh
    {ais_position_epoch_ms: now - 10 * 60000, latest_attempt_status: "ok", last_fetch_failed: false, latest_attempt_error: null},
    // Aging ok -> aging
    {ais_position_epoch_ms: now - 120 * 60000, latest_attempt_status: "ok", last_fetch_failed: false, latest_attempt_error: null},
    // Stale ok -> stale
    {ais_position_epoch_ms: now - 500 * 60000, latest_attempt_status: "ok", last_fetch_failed: false, latest_attempt_error: null},
    // Null epoch ok -> unknown
    {ais_position_epoch_ms: null, latest_attempt_status: "ok", last_fetch_failed: false, latest_attempt_error: null},
  ];
  assert.equal(ctx.vesselBucket(vessels[0]), "unknown");
  assert.equal(ctx.vesselBucket(vessels[1]), "failed");

  const counts = {fresh: 0, aging: 0, stale: 0, unknown: 0, failed: 0};
  for (const v of vessels) {
    const bucket = ctx.vesselBucket(v);
    assert.ok(bucket in counts, `unexpected bucket ${bucket}`);
    counts[bucket]++;
  }
  const sum = counts.fresh + counts.aging + counts.stale + counts.unknown + counts.failed;
  assert.equal(sum, vessels.length);
  assert.deepEqual(counts, {fresh: 1, aging: 1, stale: 1, unknown: 2, failed: 1});
});

test("formatAttemptReason returns human-readable Vietnamese labels for known reasons", () => {
  const ctx = loadDashboard();
  const reasons = [
    "chua co shipid",
    "khong co dau tau tren ban do",
    "timeout: khong co dau tau duy nhat theo shipid",
    "co nhieu dau tau trung shipid",
    "No Records Found",
  ];
  for (const raw of reasons) {
    const formatted = ctx.formatAttemptReason(raw);
    assert.equal(typeof formatted, "string", raw);
    assert.ok(formatted.trim().length > 0, raw);
    assert.notEqual(formatted, raw, `expected human-readable label for ${raw}`);
  }
});
