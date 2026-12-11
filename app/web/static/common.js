// Recent jobs live only in this browser (localStorage); the server keeps no per-user list.
(function () {
  var KEY = "recentJobs", MAX = 20;
  function read() {
    try { var v = JSON.parse(localStorage.getItem(KEY) || "[]"); return Array.isArray(v) ? v : []; }
    catch (e) { return []; }
  }
  function write(list) {
    try { localStorage.setItem(KEY, JSON.stringify(list.slice(0, MAX))); } catch (e) { /* storage blocked */ }
  }
  window.Recent = {
    list: read,
    add: function (id, filename, created) {
      write([{ id: id, filename: filename, created: created }].concat(read().filter(function (j) { return j.id !== id; })));
    },
    remove: function (id) { write(read().filter(function (j) { return j.id !== id; })); },
  };
})();
