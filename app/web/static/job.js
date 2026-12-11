(function () {
  var root = document.getElementById("job");
  var id = root.dataset.jobId;
  var url = "/api/v1/transcriptions/" + encodeURIComponent(id);
  var labels = { queued: "Queued", processing: "Processing", completed: "Completed", failed: "Failed" };
  var statusEl = document.getElementById("status");
  var bar = document.getElementById("job-progress");

  var retry = document.getElementById("retry");
  if (retry) {
    retry.addEventListener("click", function () {
      retry.disabled = true;
      fetch(url + "/retry", { method: "POST" }).then(function (r) {
        if (r.status === 202) { window.location.reload(); return null; }
        return r.json().catch(function () { return {}; });
      }).then(function (body) {
        if (!body) return;
        var box = document.getElementById("retry-error");
        box.textContent = (body.error && body.error.message) || "Retry failed.";
        box.hidden = false;
        retry.disabled = false;
      });
    });
  }

  function poll() {
    fetch(url).then(function (r) {
      if (r.status === 404) { window.location.reload(); return null; }
      return r.ok ? r.json() : null;
    }).then(function (j) {
      if (!j) return;
      if (j.status === "completed" || j.status === "failed") { window.location.reload(); return; }
      var text = labels[j.status] || j.status;
      if (j.chunks_total > 1) text += " (part " + j.chunks_completed + " of " + j.chunks_total + ")";
      statusEl.textContent = text + (j.stage ? " - " + j.stage : "");
      statusEl.className = "chip chip-" + j.status;
      bar.value = j.percent;
    }).catch(function () { /* transient: next tick retries */ });
  }

  if (root.dataset.status === "queued" || root.dataset.status === "processing") {
    setInterval(poll, 3000);
  }
})();

// Transcript view: switch between the timeline and the plain text, and copy the text.
(function () {
  var seg = document.getElementById("panel-segments"), txt = document.getElementById("panel-text");
  var tabSeg = document.getElementById("tab-segments"), tabTxt = document.getElementById("tab-text");
  var copy = document.getElementById("copy");
  if (!tabSeg) return;
  function show(text) {
    if (seg) seg.hidden = text;
    if (txt) txt.hidden = !text;
    tabSeg.setAttribute("aria-pressed", String(!text));
    tabTxt.setAttribute("aria-pressed", String(text));
  }
  tabSeg.addEventListener("click", function () { show(false); });
  tabTxt.addEventListener("click", function () { show(true); });
  if (copy && txt) {
    copy.addEventListener("click", function () {
      navigator.clipboard.writeText(txt.textContent).then(function () {
        copy.textContent = "Copied";
        setTimeout(function () { copy.textContent = "Copy text"; }, 1500);
      }, function () { copy.textContent = "Copy failed"; });
    });
  } else if (copy) { copy.hidden = true; }
})();
