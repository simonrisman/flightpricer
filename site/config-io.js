function asDateString(value) {
  if (value == null || value === "") return "";
  if (Object.prototype.toString.call(value) === "[object Date]") {
    return value.toISOString().slice(0, 10);
  }
  return String(value).slice(0, 10);
}

function normalizeConfig(config) {
  const copy = JSON.parse(JSON.stringify(config));
  copy.routes = copy.routes || [];
  copy.routes.forEach(function (route) {
    route.depart_window = route.depart_window || {};
    route.depart_window.start = asDateString(route.depart_window.start);
    route.depart_window.end = asDateString(route.depart_window.end);
    route.extra_dates = (route.extra_dates || []).map(function (extra) {
      const next = { depart: asDateString(extra.depart) };
      const ret = extra["return"] || extra.return_date;
      if (ret) next["return"] = asDateString(ret);
      if (extra.trip_length_days) next.trip_length_days = extra.trip_length_days;
      if (extra.origin) next.origin = String(extra.origin).toUpperCase();
      if (extra.dest) next.dest = String(extra.dest).toUpperCase();
      return next;
    });
  });
  return copy;
}

function utcDate(iso) {
  const parts = String(iso).split("-").map(Number);
  return new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
}

function daysBetween(start, end) {
  return Math.round((utcDate(end) - utcDate(start)) / 86400000);
}

function nightsLabel(route) {
  const lengths = (route.trip_length_days || [])
    .map(Number)
    .filter(function (length) { return length > 0; })
    .sort(function (a, b) { return a - b; });
  if (!lengths.length) return "";
  if (lengths.length === 1) return lengths[0] + " nights";
  const contiguous = lengths.every(function (length, index) {
    return index === 0 || length === lengths[index - 1] + 1;
  });
  if (contiguous) return lengths[0] + "\u2013" + lengths[lengths.length - 1] + " nights";
  return lengths.join(", ") + " nights";
}

globalThis.normalizeConfig = normalizeConfig;
globalThis.daysBetween = daysBetween;
globalThis.nightsLabel = nightsLabel;
