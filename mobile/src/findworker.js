// Runs one search after another outside the page: see searcher() in find.js, which ends it when it takes too long.
import { work } from "./find.js";

onmessage = ({ data }) => {
  let result;
  try { result = work(data); } catch { result = { matches: [], n: 0, error: "Search failed" }; }
  postMessage(result);
};
postMessage({ ready: true });
