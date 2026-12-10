(function () {
  var STORAGE_KEY = "cwd_lang_filter";

  function readPref() {
    try {
      return window.localStorage.getItem(STORAGE_KEY) || "all";
    } catch (e) {
      return "all";
    }
  }

  function writePref(val) {
    try {
      window.localStorage.setItem(STORAGE_KEY, val);
    } catch (e) {
      /* ignore blocked storage */
    }
  }

  function applyFilter(mode) {
    var hideDanish = mode === "hide_da";
    var rows = document.querySelectorAll("tr[data-danish]");
    for (var i = 0; i < rows.length; i++) {
      var val = rows[i].getAttribute("data-danish");
      if (hideDanish && val === "required") {
        rows[i].classList.add("hidden-lang");
      } else {
        rows[i].classList.remove("hidden-lang");
      }
    }
    var btns = document.querySelectorAll(".lang-btn[data-mode]");
    for (var j = 0; j < btns.length; j++) {
      var active = btns[j].getAttribute("data-mode") === mode;
      btns[j].classList.toggle("active", active);
      btns[j].setAttribute("aria-pressed", active ? "true" : "false");
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    var btns = document.querySelectorAll(".lang-btn[data-mode]");
    for (var i = 0; i < btns.length; i++) {
      btns[i].addEventListener("click", function () {
        var mode = this.getAttribute("data-mode") || "all";
        writePref(mode);
        applyFilter(mode);
      });
    }
    applyFilter(readPref());
  });
})();
