const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "chrome-extension-tau", "public-search.js"), "utf8");

async function pairedLookup(name, mmsi, results, profiles) {
  const searches = [];
  const inspected = [];
  const context = vm.createContext({name, mmsi, stopReason: () => "", console});
  vm.runInContext(source, context);
  context.searchPublicCandidates = async query => { searches.push(query); return results[query] || []; };
  context.fetchPublicDetails = async shipid => { inspected.push(shipid); return profiles[shipid]; };
  const data = await vm.runInContext("lookupVessel(name, mmsi)", context);
  return {result: JSON.parse(JSON.stringify(data)), searches, inspected};
}

test("reads the public numeric search result's MMSI and shipid from the same row", () => {
  const row = {innerText: "563213100(MMSI)\nWood Chip Carrier [SG]"};
  const anchor = {
    getClientRects: () => [1],
    closest: selector => selector.includes('[role="listitem"]') ? row : null,
    getAttribute: name => name === "href" ? "https://www.marinetraffic.com/en/ais/details/ships/shipid:686512" : null,
  };
  const document = {title: "MarineTraffic", body: {innerText: ""}, querySelectorAll: () => [anchor]};
  const result = vm.runInNewContext(source + '\nreadPublicSearch("results", "563213100", [])', {document});
  assert.equal(result.candidates.length, 1);
  assert.equal(result.candidates[0].mmsi, "563213100");
  assert.equal(result.candidates[0].shipid, "686512");
});

test("reads the public details table only for the requested shipid", () => {
  const row = {getClientRects: () => [1], cells: [{innerText: "Position received"}, {innerText: "6 mins ago"}]};
  const document = {title: "BATAVIA EXPRESS (IMO 9539987)", body: {innerText: "MMSI: 563213100"},
    querySelectorAll: () => [row]};
  const location = {pathname: "/en/ais/details/ships/shipid:686512"};
  const result = vm.runInNewContext(source + '\nreadPublicVesselDetails(686512, [])', {document, location});
  assert.equal(result.mmsi, "563213100");
  assert.equal(result.name, "BATAVIA EXPRESS");
  assert.equal(result.ageLabel, "6 mins ago");
  const other = vm.runInNewContext(source + '\nreadPublicVesselDetails(686513, [])', {document, location});
  assert.equal(other.mmsi, undefined);
  assert.equal(result.vesselType, null);
});

test("reads the public Vessel type row, not the category or subtype rows", () => {
  // Mẫu đo thật trên trang hồ sơ MarineTraffic ngày 20/12/2026.
  const body = "EN MAY\nBulk Carrier\nIMO: 9789829\nMMSI\n636017372\nCall sign\nD5KO9\n" +
    "Vessel category\nDry Cargo\nVessel type\nBulk Carrier\nVessel subtype\nSelf Discharging\nService Status\nUpgrade to unlock";
  const document = {title: "MarineTraffic", body: {innerText: body}, querySelectorAll: () => []};
  const location = {pathname: "/en/ais/details/ships/shipid:5210340"};
  const result = vm.runInNewContext(source + '\nreadPublicVesselDetails(5210340, [])', {document, location});
  assert.equal(result.mmsi, "636017372");
  assert.equal(result.vesselType, "Bulk Carrier");
});

test("verifies the exact name search result against the public profile MMSI", async () => {
  const {result, searches, inspected} = await pairedLookup("TAU MAU", "001234567", {
    "TAU MAU": [{shipid: "1", name: "TAU MAU 02"}, {shipid: "2", name: "TAU MAU"}],
  }, {"2": {name: "Tau  Mau", mmsi: "001234567"}});
  assert.deepEqual(result.candidates, [{shipid: "2", name: "Tau  Mau", mmsi: "001234567"}]);
  assert.deepEqual(searches, ["TAU MAU"]);
  assert.deepEqual(inspected, ["2"]);
});

test("falls back to MMSI and rejects both a name-only and an MMSI-only match", async () => {
  const {result, searches, inspected} = await pairedLookup("NGO QUYEN", "574000111", {
    "NGO QUYEN": [{shipid: "1", name: "NGO QUYEN"}],
    "574000111": [{shipid: "1", name: "574000111"}, {shipid: "2", name: "574000111"}],
  }, {"1": {name: "NGO QUYEN", mmsi: "000000001"}, "2": {name: "OC GAO", mmsi: "574000111"}});
  assert.match(result.error, /Chưa tìm thấy hồ sơ công khai/);
  assert.deepEqual(searches, ["NGO QUYEN", "574000111"]);
  assert.deepEqual(inspected, ["1", "2"]);
});

test("does not select among multiple exact matches or after hitting the profile limit", async () => {
  const match = {name: "VIFISH 24", mmsi: "574952599"};
  const candidates = ["1", "2", "3", "4", "5", "6"].map(shipid => ({shipid, name: "574952599"}));
  const results = {"574952599": candidates};
  const profiles = {"1": match, "2": match};
  const ambiguous = await pairedLookup("VIFISH 24", "574952599", results, profiles);
  assert.match(ambiguous.result.error, /nhiều hồ sơ/);
  const incomplete = await pairedLookup("VIFISH 24", "574952599", results, {"1": match});
  assert.match(incomplete.result.error, /Chưa đọc đủ hồ sơ/);
  assert.deepEqual(incomplete.inspected, ["1", "2", "3", "4", "5"]);
});
