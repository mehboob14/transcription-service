(function () {
  var form = document.getElementById("upload-form");
  var errorBox = document.getElementById("form-error");
  var bar = document.getElementById("progress");
  var submit = document.getElementById("submit");

  function showError(message) {
    errorBox.textContent = message; // textContent only: server text is never parsed as HTML
    errorBox.hidden = false;
  }

  // Server messages are already user-readable; only fall back to generic text when there is none.
  function friendly(status, err, retryAfter) {
    if (err.message) return err.message;
    if (status === 413) return "That file is too large.";
    if (status === 429) return "Too many requests. Please wait a bit and try again.";
    if (status >= 500) return "The service is having trouble. Please try again in a moment.";
    return "The upload failed. Please try again.";
  }

  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    errorBox.hidden = true;
    var file = document.getElementById("file").files[0];
    if (!file) { showError("Choose an audio file first."); return; }
    var data = new FormData();
    data.append("file", file);
    data.append("word_timestamps", document.getElementById("word_timestamps").checked ? "true" : "false");

    var xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/v1/transcriptions");
    xhr.upload.onprogress = function (e) {
      if (e.lengthComputable) { bar.hidden = false; bar.value = Math.round((100 * e.loaded) / e.total); }
    };
    xhr.onload = function () {
      var body = {};
      try { body = JSON.parse(xhr.responseText); } catch (e) { /* non-JSON */ }
      if (xhr.status === 202 && body.id) {
        window.Recent.add(body.id, body.original_filename, body.created_at);
        window.location.href = "/jobs/" + encodeURIComponent(body.id);
        return;
      }
      submit.disabled = false;
      bar.hidden = true;
      showError(friendly(xhr.status, body.error || {}, xhr.getResponseHeader("Retry-After")));
    };
    xhr.onerror = function () { submit.disabled = false; bar.hidden = true; showError("Network error. Please try again."); };
    submit.disabled = true;
    xhr.send(data);
  });

  // Recent jobs: show stored ones with live status, drop those the server no longer has.
  var list = document.getElementById("recent");
  var empty = document.getElementById("recent-empty");
  window.Recent.list().forEach(function (job) {
    var li = document.createElement("li");
    var a = document.createElement("a");
    a.href = "/jobs/" + encodeURIComponent(job.id);
    a.textContent = job.filename;
    var status = document.createElement("span");
    status.textContent = "…";
    var when = document.createElement("span");
    when.className = "hint";
    when.textContent = job.created ? new Date(job.created).toLocaleString() : "";
    li.append(a, status, when);
    list.appendChild(li);
    empty.hidden = true;
    fetch("/api/v1/transcriptions/" + encodeURIComponent(job.id)).then(function (r) {
      if (r.status === 404) { window.Recent.remove(job.id); li.remove(); if (!list.children.length) empty.hidden = false; return null; }
      return r.ok ? r.json() : null;
    }).then(function (j) { if (j) status.textContent = j.status; }).catch(function () { status.textContent = "?"; });
  });
})();
