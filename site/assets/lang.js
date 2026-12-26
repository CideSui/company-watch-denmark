(function () {
  var LANG_KEY = "cwd_lang_filter";
  var DEG_KEY = "cwd_degree_filter";

  function readPref(key, fallback) {
    try {
      return window.localStorage.getItem(key) || fallback;
    } catch (e) {
      return fallback;
    }
  }

  function writePref(key, val) {
    try {
      window.localStorage.setItem(key, val);
    } catch (e) {
      /* ignore blocked storage */
    }
  }

  function matchesDegree(rowDeg, filterVal) {
    if (!filterVal || filterVal === "all") return true;
    if (filterVal === "cs") {
      return rowDeg === "computer science" || rowDeg === "computer science + engineering";
    }
    if (filterVal === "eng") {
      return rowDeg === "engineering" || rowDeg === "computer science + engineering";
    }
    return rowDeg === filterVal;
  }

  function applyFilters(langMode, degMode) {
    var hideDanish = langMode === "hide_da";
    var langRows = document.querySelectorAll("tr[data-danish]");
    for (var i = 0; i < langRows.length; i++) {
      var val = langRows[i].getAttribute("data-danish");
      if (hideDanish && val === "required") {
        langRows[i].classList.add("hidden-lang");
      } else {
        langRows[i].classList.remove("hidden-lang");
      }
    }
    var degRows = document.querySelectorAll("tr[data-degree]");
    for (var k = 0; k < degRows.length; k++) {
      var degVal = degRows[k].getAttribute("data-degree") || "not mentioned";
      if (matchesDegree(degVal, degMode)) {
        degRows[k].classList.remove("hidden-degree");
      } else {
        degRows[k].classList.add("hidden-degree");
      }
    }
    var btns = document.querySelectorAll(".lang-btn[data-mode]");
    for (var j = 0; j < btns.length; j++) {
      var active = btns[j].getAttribute("data-mode") === langMode;
      btns[j].classList.toggle("active", active);
      btns[j].setAttribute("aria-pressed", active ? "true" : "false");
    }
    var selects = document.querySelectorAll(".degree-filter");
    for (var m = 0; m < selects.length; m++) {
      selects[m].value = degMode;
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    var currentLang = readPref(LANG_KEY, "all");
    var currentDeg = readPref(DEG_KEY, "all");

    var btns = document.querySelectorAll(".lang-btn[data-mode]");
    for (var i = 0; i < btns.length; i++) {
      btns[i].addEventListener("click", function () {
        currentLang = this.getAttribute("data-mode") || "all";
        writePref(LANG_KEY, currentLang);
        applyFilters(currentLang, currentDeg);
      });
    }
    var selects = document.querySelectorAll(".degree-filter");
    for (var j = 0; j < selects.length; j++) {
      selects[j].addEventListener("change", function () {
        currentDeg = this.value || "all";
        writePref(DEG_KEY, currentDeg);
        applyFilters(currentLang, currentDeg);
      });
    }
    applyFilters(currentLang, currentDeg);
  });
})();
