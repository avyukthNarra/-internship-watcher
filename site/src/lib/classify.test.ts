import { test } from "node:test";
import assert from "node:assert/strict";
import { ageLabel, inferCategory, inferLevel, initials, timeGroup, workMode } from "./classify.ts";

test("inferLevel spots graduate-only titles", () => {
  assert.equal(inferLevel("PhD Research Intern, Robotics"), "grad");
  assert.equal(inferLevel("Ph.D. Machine Learning Intern"), "grad");
  assert.equal(inferLevel("Software Engineer Intern (Master's)"), "grad");
  assert.equal(inferLevel("MS Intern - Hardware"), "grad");
  assert.equal(inferLevel("MBA Product Intern"), "grad");
  assert.equal(inferLevel("Graduate Student Intern"), "grad");
  assert.equal(inferLevel("Software Engineering Intern"), "bs");
  assert.equal(inferLevel("Systems Engineering Intern"), "bs");
  assert.equal(inferLevel("New Graduate Software Engineer"), "bs");
});

test("inferCategory prefers the title, then the source column", () => {
  assert.equal(inferCategory("Quantitative Trading Intern", null), "Quant");
  assert.equal(inferCategory("Machine Learning Engineer Intern", "Software"), "ML / AI");
  assert.equal(inferCategory("Embedded Software Engineer Intern", null), "Embedded");
  assert.equal(inferCategory("Data Analytics Intern", null), "Data");
  assert.equal(inferCategory("Information Systems Analyst Intern", null), "IT");
  assert.equal(inferCategory("IT Support Intern", null), "IT");
  assert.equal(inferCategory("Full-Stack Developer Intern", null), "SWE");
  assert.equal(inferCategory("Associate Product Manager Intern", null), "PM");
  assert.equal(inferCategory("Intern, Commercial", "Hardware"), "Hardware");
  assert.equal(inferCategory("Business Intern", null), null);
  assert.equal(inferCategory("Business Intern", "Unknown"), null);
  // "it" as an ordinary word must not become IT.
  assert.equal(inferCategory("Make it real intern", null), null);
});

test("initials use up to two words", () => {
  assert.equal(initials("Northrop Grumman"), "NG");
  assert.equal(initials("Tesla"), "T");
  assert.equal(initials("D. E. Shaw"), "DE");
  assert.equal(initials(""), "?");
});

test("workMode reads the location string", () => {
  assert.equal(workMode("Remote, US"), "Remote");
  assert.equal(workMode("Austin, TX (Hybrid)"), "Hybrid");
  assert.equal(workMode("Palo Alto, CA"), null);
});

test("ageLabel is compact", () => {
  const now = Date.UTC(2026, 11, 2, 12);
  assert.equal(ageLabel(now - 10_000, now), "1m");
  assert.equal(ageLabel(now - 24 * 60_000, now), "24m");
  assert.equal(ageLabel(now - 3 * 3_600_000, now), "3h");
  assert.equal(ageLabel(now - 50 * 3_600_000, now), "2d");
});

test("timeGroup uses the viewer's calendar day", () => {
  const now = Date.UTC(2026, 11, 2, 15); // 09:00 in Chicago
  assert.equal(timeGroup(now - 20 * 60_000, now, "America/Chicago"), "Last hour");
  assert.equal(timeGroup(Date.UTC(2026, 11, 2, 7), now, "America/Chicago"), "Earlier today"); // 01:00 local
  assert.equal(timeGroup(Date.UTC(2026, 11, 2, 5), now, "America/Chicago"), "Yesterday"); // 23:00 local the day before
  assert.equal(timeGroup(Date.UTC(2026, 11, 2, 5), now, "UTC"), "Earlier today");
  assert.equal(timeGroup(Date.UTC(2026, 10, 28, 12), now, "UTC"), "This week");
  assert.equal(timeGroup(Date.UTC(2026, 10, 20, 12), now, "UTC"), "Older");
});
