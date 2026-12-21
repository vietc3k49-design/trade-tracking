"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");

const parser = require("../chrome-extension-may-bay/fr24-parser.js");

test("exports parsePanel, parseAircraftHistory, and identityMatches functions", () => {
  assert.equal(typeof parser.parsePanel, "function");
  assert.equal(typeof parser.parseAircraftHistory, "function");
  assert.equal(typeof parser.identityMatches, "function");
});

test("parsePanel extracts valid FR24 panel fields", () => {
  const panelText = [
    "VJC123",
    "VN-A633",
    "Airbus A321-271NX",
    "ICAO 24-BIT 888055",
    "BAROMETRIC ALTITUDE 35,000 ft",
    "GROUND SPEED 452 kt",
    "TRACK 145°",
    "LATITUDE 16.0544",
    "LONGITUDE 108.2022",
  ].join("\n");

  const parsed = parser.parsePanel(panelText);
  assert.equal(parsed.registration, "VN-A633");
  assert.equal(parsed.callsign, "VJC123");
  assert.equal(parsed.icao_hex, "888055");
  assert.equal(parsed.lat, 16.0544);
  assert.equal(parsed.lon, 108.2022);
  assert.equal(parsed.altitude_ft, 35000);
  assert.equal(parsed.ground_speed_kt, 452);
  assert.equal(parsed.track_deg, 145);
});

test("parsePanel resists false positive callsigns like DEC2026 and UTC07", () => {
  const withoutCallsign = [
    "20 DEC2026 UTC07",
    "VN-A633",
    "ICAO 24-BIT 888055",
    "LATITUDE 21.0285",
    "LONGITUDE 105.8542",
  ].join("\n");

  const parsedNoCs = parser.parsePanel(withoutCallsign);
  assert.equal(parsedNoCs.callsign, null);

  const beforeCallsign = [
    "Updated DEC2026 UTC07",
    "VJC123",
    "VN-A633",
    "LATITUDE 21.0285",
    "LONGITUDE 105.8542",
  ].join("\n");

  const parsedWithCs = parser.parsePanel(beforeCallsign);
  assert.equal(parsedWithCs.callsign, "VJC123");
});

test("parsePanel extracts non-hyphenated registration such as N123AB", () => {
  const panelText = [
    "UAL456",
    "REGISTRATION N123AB",
    "ICAO 24-BIT A0B1C2",
    "LATITUDE 37.6213",
    "LONGITUDE -122.3790",
  ].join("\n");

  const parsed = parser.parsePanel(panelText);
  assert.equal(parsed.registration, "N123AB");
  assert.equal(parsed.callsign, "UAL456");
  assert.equal(parsed.icao_hex, "A0B1C2");
  assert.equal(parsed.lat, 37.6213);
  assert.equal(parsed.lon, -122.379);
});

test("parsePanel does not use GPS ALTITUDE when barometric altitude is missing or N/A", () => {
  const naBaroText = [
    "VJC123",
    "VN-A633",
    "BAROMETRIC ALTITUDE N/A",
    "GPS ALTITUDE 36,200 ft",
    "LATITUDE 21.0285",
    "LONGITUDE 105.8542",
  ].join("\n");

  assert.equal(parser.parsePanel(naBaroText).altitude_ft, null);

  const onlyGpsText = [
    "VJC123",
    "VN-A633",
    "GPS ALTITUDE 36,200 ft",
    "GROUND SPEED 430 kt",
    "LATITUDE 21.0285",
    "LONGITUDE 105.8542",
  ].join("\n");

  assert.equal(parser.parsePanel(onlyGpsText).altitude_ft, null);
});

test("identityMatches handles exact match, conflict rejection, and no-ID rejection", () => {
  const parsed = {
    registration: "VN-A633",
    icao_hex: "888055",
    callsign: "VJC123",
  };

  // Exact match (all fields and normalized case/hyphen)
  assert.equal(
    parser.identityMatches(
      { registration: "VN-A633", icao_hex: "888055", callsign: "VJC123" },
      parsed
    ),
    true
  );
  assert.equal(
    parser.identityMatches(
      { registration: "vna633", icao_hex: null, callsign: null },
      parsed
    ),
    true
  );

  // Conflict rejection (one field matches, another conflicts)
  assert.equal(
    parser.identityMatches(
      { registration: "VN-A633", icao_hex: "888999", callsign: "VJC123" },
      parsed
    ),
    false
  );
  assert.equal(
    parser.identityMatches(
      { registration: "VN-A633", icao_hex: "888055", callsign: "HVN999" },
      parsed
    ),
    false
  );

  // No-ID rejection (empty expected/parsed or disjoint non-overlapping fields)
  assert.equal(parser.identityMatches({}, parsed), false);
  assert.equal(
    parser.identityMatches({ registration: "VN-A633" }, { callsign: "VJC123" }),
    false
  );
  assert.equal(parser.identityMatches({}, {}), false);
});

test("parseAircraftHistory parses landed row with origin, destination, landed_at, and callsign", () => {
  const historyText = [
    "DATE\tFROM\tTO\tFLIGHT\tFLIGHT TIME\tSTD\tATD\tSTA\tSTATUS",
    "20 Dec 2026\tHanoi (HAN)\tCebu (CEB)\tHVN643\t2:45\t20:55\t21:00\t23:40\tLANDED 23:45",
  ].join("\n");

  const parsed = parser.parseAircraftHistory(historyText);
  assert.equal(parsed.flight_status, "landed");
  assert.equal(parsed.origin, "HAN");
  assert.equal(parsed.destination, "CEB");
  assert.equal(parsed.landed_at, "23:45");
  assert.equal(parsed.callsign, "HVN643");
});

test("parseAircraftHistory prefers live row over older landed row", () => {
  const historyText = [
    "DATE\tFROM\tTO\tFLIGHT\tFLIGHT TIME\tSTD\tATD\tSTA\tSTATUS",
    "21 Dec 2026\tHo Chi Minh City (SGN)\tHanoi (HAN)\tHVN210\t—\t06:00\t06:05\t08:10\tLIVE",
    "20 Dec 2026\tHanoi (HAN)\tHo Chi Minh City (SGN)\tHVN209\t2:05\t21:00\t21:05\t23:10\tLANDED 23:15",
  ].join("\n");

  const parsed = parser.parseAircraftHistory(historyText);
  assert.equal(parsed.flight_status, "live");
  assert.equal(parsed.origin, "SGN");
  assert.equal(parsed.destination, "HAN");
  assert.equal(parsed.callsign, "HVN210");
});

test("parseAircraftHistory returns unknown for empty or unrecognized text", () => {
  assert.equal(parser.parseAircraftHistory("").flight_status, "unknown");
  assert.equal(parser.parseAircraftHistory("No flight data available").flight_status, "unknown");
});

test("parseAircraftHistory skips Scheduled rows and parses FR24 IATA+ICAO badge format", () => {
  const historyText = [
    "DATE",
    "FROM",
    "TO",
    "FLIGHT",
    "STD",
    "ATD",
    "STA",
    "STATUS",
    "22 Dec 2026\tHo Chi Minh City SGN VVTS\tHanoi HAN VVNB\tVN216\t06:00\t—\t08:05\tScheduled",
    "21 Dec 2026\tDa Nang DAD VVDN\tHo Chi Minh City SGN VVTS\tVN135\t21:30\t—\t22:55\tScheduled",
    "21 Dec 2026\tHanoi HAN VVNB\tHo Chi Minh City SGN VVTS\tVN215\t17:40\t17:45\t19:45\tLanded 7:45 PM",
  ].join("\n");

  const parsed = parser.parseAircraftHistory(historyText);
  assert.equal(parsed.flight_status, "landed");
  assert.equal(parsed.origin, "HAN");
  assert.equal(parsed.destination, "SGN");
  assert.equal(parsed.landed_at, "7:45 PM");
  assert.equal(parsed.callsign, "VN215");

  // Multi-line badge cells with Scheduled row above Landed row
  const multiLineHistory = [
    "Flight history",
    "22 Dec 2026",
    "Ho Chi Minh City",
    "SGN",
    "VVTS",
    "Hanoi",
    "HAN",
    "VVNB",
    "VN216",
    "Scheduled",
    "21 Dec 2026",
    "Hanoi",
    "HAN",
    "VVNB",
    "Ho Chi Minh City",
    "SGN",
    "VVTS",
    "VN215",
    "STD",
    "ATD",
    "STA",
    "Landed 7:45 PM",
  ].join("\n");

  const parsedMulti = parser.parseAircraftHistory(multiLineHistory);
  assert.equal(parsedMulti.flight_status, "landed");
  assert.equal(parsedMulti.origin, "HAN");
  assert.equal(parsedMulti.destination, "SGN");
  assert.equal(parsedMulti.landed_at, "7:45 PM");
  assert.equal(parsedMulti.callsign, "VN215");
});

test("parseAircraftHistory extracts concatenated IATA+ICAO badges without whitespace", () => {
  const historyText = "Hanoi HANVVNB Ho Chi Minh City SGNVVTS VJ6034 Landed 11:07 PM";
  const parsed = parser.parseAircraftHistory(historyText);
  assert.equal(parsed.flight_status, "landed");
  assert.equal(parsed.origin, "HAN");
  assert.equal(parsed.destination, "SGN");
  assert.equal(parsed.callsign, "VJ6034");
  assert.equal(parsed.landed_at, "11:07 PM");
});

test("parseAircraftHistory treats Estimated row as live and does not fall through to older Landed row", () => {
  const historyText = [
    "DATE\tFROM\tTO\tFLIGHT\tSTD\tATD\tSTA\tSTATUS",
    "22 Dec 2026\tTokyo NRT RJAA\tHanoi HAN VVNB\tVN311\t09:30\t—\t13:45\tScheduled",
    "21 Dec 2026 Hanoi HAN VVNB Tokyo NRT RJAA VN310 Estimated 06:30",
    "20 Dec 2026\tHo Chi Minh City SGN VVTS\tHanoi HAN VVNB\tVN218\t21:00\t21:05\t23:15\tLanded 11:18 PM",
  ].join("\n");

  const parsed = parser.parseAircraftHistory(historyText);
  assert.equal(parsed.flight_status, "live");
  assert.equal(parsed.callsign, "VN310");
  assert.equal(parsed.origin, "HAN");
  assert.equal(parsed.destination, "NRT");
  assert.equal(parsed.landed_at, null);
});

test("flightsConflict distinguishes same ICAO/IATA flight from different flight numbers", () => {
  assert.equal(typeof parser.flightsConflict, "function");
  assert.equal(parser.flightsConflict("HVN257", "VN257"), false);
  assert.equal(parser.flightsConflict("VJC1925", "VJ1925"), false);
  assert.equal(parser.flightsConflict("VJC1925", "VJ123"), true);
  assert.equal(parser.flightsConflict("HVN257", "VN680"), true);
  assert.equal(parser.flightsConflict(null, "VN257"), false);
  assert.equal(parser.flightsConflict("HVN257", ""), false);
  assert.equal(parser.flightsConflict(undefined, undefined), false);
});
