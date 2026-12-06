(function () {
  "use strict";

  const BALL_COLOR_SEQUENCE = ["red", "blue", "green"];

  const CHOOSE = function (n, k) {
    if (k < 0 || k > n) return 0;
    let result = 1;
    for (let index = 1; index <= k; index += 1) {
      result = (result * (n - index + 1)) / index;
    }
    return result;
  };

  function tierFor(ticket, draw) {
    const main = new Set(draw[2]);
    const mainHits = ticket.reduce(
      (count, number) => count + (main.has(number) ? 1 : 0),
      0
    );
    const specialHit = ticket.includes(draw[3]);
    if (mainHits === 6) return 1;
    if (mainHits === 5) return specialHit ? 2 : 3;
    if (mainHits === 4) return specialHit ? 4 : 5;
    if (mainHits === 3) return specialHit ? 6 : 7;
    return null;
  }

  function probabilities() {
    const total = CHOOSE(49, 6) * 43;
    return [
      43 / total,
      (6 * 43) / total,
      (6 * 43 * 42) / total,
      (CHOOSE(6, 4) * 2 * CHOOSE(43, 2)) / total,
      (CHOOSE(6, 4) * CHOOSE(43, 2) * 41) / total,
      (CHOOSE(6, 3) * 3 * CHOOSE(43, 3)) / total,
      (CHOOSE(6, 3) * CHOOSE(43, 3) * 40) / total
    ];
  }

  function analyzeTicket(ticket, draws, stats, now) {
    const odds = probabilities();
    const hits = Array(7).fill(0);
    const fivePlus = [];
    const exactMatches = [];
    let bestTier = null;
    let bestDraw = null;
    let spent = 0;
    let won = 0;

    draws.forEach(function (draw) {
      spent += draw[4];
      const tier = tierFor(ticket, draw);
      if (tier !== null) {
        hits[tier - 1] += 1;
        won += draw[6][tier - 1];
        if (bestTier === null || tier < bestTier || (tier === bestTier && draw[1] >= bestDraw[1])) {
          bestTier = tier;
          bestDraw = draw;
        }
      }
      const mainHits = ticket.filter(function (number) {
        return draw[2].includes(number);
      }).length;
      if (mainHits >= 5) fivePlus.push({ draw: draw, mainHits: mainHits, tier: tier });
      if (mainHits === 6) exactMatches.push(draw);
    });

    const today = now === undefined ? Date.now() : now;
    const yearAgo = today - 365 * 24 * 60 * 60 * 1000;
    const recentDrawCount = draws.filter(function (draw) {
      const timestamp = Date.parse(draw[1] + "T00:00:00Z");
      return timestamp >= yearAgo && timestamp <= today;
    }).length;
    const drawsPerYear = recentDrawCount;
    const anyPrizeProbability = odds.reduce(function (sum, probability) {
      return sum + probability;
    }, 0);

    const averages = Array(7).fill(null);
    const averageSampleCounts = Array(7).fill(0);
    for (let tierIndex = 0; tierIndex < 3; tierIndex += 1) {
      const values = draws.filter(function (draw) {
        return draw[4] === 10 &&
          draw[6][tierIndex] !== 0 &&
          draw[7][tierIndex] !== 0;
      }).map(function (draw) {
        return draw[6][tierIndex];
      });
      if (!values.length) throw new Error("Missing unit-bet-10 dividends");
      averages[tierIndex] =
        values.reduce(function (sum, value) { return sum + value; }, 0) /
        values.length;
      averageSampleCounts[tierIndex] = values.length;
    }

    const fixedDividends = [];
    for (let tierIndex = 3; tierIndex < 7; tierIndex += 1) {
      const values = new Set(
        draws
          .filter(function (draw) { return draw[4] === 10; })
          .map(function (draw) { return draw[6][tierIndex]; })
      );
      if (values.size !== 1) throw new Error("Fixed unit-bet-10 dividend check failed");
      const value = values.values().next().value;
      fixedDividends.push(value);
      averages[tierIndex] = value;
      averageSampleCounts[tierIndex] = draws.filter(function (draw) {
        return draw[4] === 10;
      }).length;
    }

    const expectedReturnByTier = odds.map(function (probability, index) {
      return probability * averages[index];
    });
    const expectedReturn = expectedReturnByTier.reduce(function (sum, value) {
      return sum + value;
    }, 0);
    return {
      hits: hits,
      expectedHits: odds.map(function (probability) { return probability * draws.length; }),
      bestTier: bestTier,
      bestDraw: bestDraw,
      fivePlus: fivePlus,
      exactMatches: exactMatches,
      spent: spent,
      won: won,
      net: won - spent,
      returnPercent: spent ? (won / spent) * 100 : 0,
      drawsPerYear: drawsPerYear,
      expectedYearsAny: drawsPerYear ? 1 / (drawsPerYear * anyPrizeProbability) : null,
      expectedYearsFirst: drawsPerYear ? 1 / (drawsPerYear * odds[0]) : null,
      odds: odds,
      expectedReturn: expectedReturn,
      expectedReturnPercent: (expectedReturn / 10) * 100,
      averageDividends: averages.slice(0, 3),
      averageSampleCounts: averageSampleCounts,
      expectedReturnByTier: expectedReturnByTier,
      fixedDividends: fixedDividends,
      stats: stats
    };
  }

  const logic = {
    tierFor: tierFor,
    ballColor: ballColor,
    probabilities: probabilities,
    analyzeTicket: analyzeTicket
  };
  if (typeof window !== "undefined") window.NumberAnalysisLogic = logic;
  if (typeof document === "undefined") return;

  const text = window.APP_STRINGS["zh-HK"];
  const root = document.getElementById("app");
  const footer = document.getElementById("footer");
  const skipLink = document.getElementById("skip-link");
  if (!root || !footer || !skipLink) return;
  skipLink.textContent = text.skipToContent;

  const numberFormat = new Intl.NumberFormat(text.dateLocale, {
    maximumFractionDigits: 2
  });
  const integerFormat = new Intl.NumberFormat(text.dateLocale, {
    maximumFractionDigits: 0
  });
  let draws = [];
  let siteStats = {};
  let selected = [];
  let statusNode;
  let countNode;
  let gridNode;
  let analyzeButton;
  let resultsNode;

  function format(template, values) {
    return template.replace(/\{(\w+)\}/g, function (_, key) {
      return values[key] === undefined ? "" : values[key];
    });
  }

  function number(value, decimals) {
    return new Intl.NumberFormat(text.dateLocale, {
      minimumFractionDigits: decimals || 0,
      maximumFractionDigits: decimals === undefined ? 2 : decimals
    }).format(value);
  }

  function money(value) {
    return text.currencyPrefix + integerFormat.format(Math.round(value));
  }

  function decimalMoney(value) {
    return text.currencyPrefix + numberFormat.format(value);
  }

  function el(tag, className, content) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (content !== undefined && content !== null) node.textContent = content;
    return node;
  }

  function dateLabel(isoDate) {
    return isoDate;
  }

  function ballColor(numberValue) {
    return BALL_COLOR_SEQUENCE[(numberValue - 1) % BALL_COLOR_SEQUENCE.length];
  }

  function numberAria(numberValue, isSelected) {
    const colorName = text.ballColorNames[ballColor(numberValue)];
    return format(
      isSelected ? text.selectedNumberAria : text.numberAria,
      { number: numberValue, color: colorName }
    );
  }

  function createPage() {
    root.replaceChildren();
    const header = el("header", "page-header");
    header.append(
      el("h1", "", text.pageTitle),
      el("p", "intro", text.pageIntro)
    );
    root.append(header);

    const picker = el("section", "panel");
    picker.setAttribute("aria-labelledby", "picker-title");
    picker.append(
      el("h2", "", text.pickerTitle),
      el("p", "help-text", text.pickerHelp)
    );
    picker.querySelector("h2").id = "picker-title";
    countNode = el("p", "selection-list");
    countNode.setAttribute("aria-live", "polite");
    picker.append(countNode);
    gridNode = el("div", "number-grid");
    gridNode.setAttribute("role", "group");
    gridNode.setAttribute("aria-label", text.pickerTitle);
    for (let numberValue = 1; numberValue <= 49; numberValue += 1) {
      const button = el("button", "number-button");
      button.append(el("span", "number-label", String(numberValue)));
      button.type = "button";
      button.dataset.number = String(numberValue);
      button.dataset.color = ballColor(numberValue);
      button.setAttribute("aria-pressed", "false");
      button.setAttribute("aria-label", numberAria(numberValue, false));
      gridNode.append(button);
    }
    gridNode.addEventListener("click", handleNumberClick);
    picker.append(gridNode);

    const toolbar = el("div", "toolbar");
    const randomButton = el("button", "action-button", text.randomButton);
    randomButton.type = "button";
    randomButton.addEventListener("click", chooseRandom);
    const clearButton = el("button", "action-button", text.clearButton);
    clearButton.type = "button";
    clearButton.addEventListener("click", clearSelection);
    analyzeButton = el("button", "action-button primary", text.analyzeButton);
    analyzeButton.type = "button";
    analyzeButton.disabled = true;
    analyzeButton.addEventListener("click", showResults);
    toolbar.append(randomButton, clearButton, analyzeButton);
    picker.append(toolbar);
    statusNode = el("p", "status");
    statusNode.setAttribute("role", "status");
    statusNode.setAttribute("aria-live", "polite");
    picker.append(statusNode);
    root.append(picker);

    resultsNode = el("div");
    resultsNode.id = "results";
    resultsNode.setAttribute("aria-live", "polite");
    root.append(resultsNode);
    updateSelection();

    const footerDetails = el("details", "footer-details");
    const footerSummary = el("summary", "", text.footerSummary);
    const disclaimer = el("section", "footer-section");
    disclaimer.append(
      el("h2", "", text.disclaimerTitle),
      el("p", "", text.disclaimer)
    );
    const sources = el("section", "footer-section");
    sources.append(
      el("h2", "", text.sourcesTitle),
      el("p", "", text.sourceHkjc),
      el("p", "", text.sourceOne),
      el("p", "", text.sourceTwo)
    );
    footerDetails.append(footerSummary, disclaimer, sources);
    footer.replaceChildren(footerDetails);
  }

  function updateSelection() {
    countNode.textContent = format(text.pickerCount, { selected: selected.length });
    analyzeButton.disabled = selected.length !== 6 || draws.length === 0;
    gridNode.querySelectorAll("button").forEach(function (button) {
      const value = Number(button.dataset.number);
      const isSelected = selected.includes(value);
      button.setAttribute("aria-pressed", String(isSelected));
      button.setAttribute(
        "aria-label",
        numberAria(value, isSelected)
      );
    });
    resultsNode.replaceChildren();
  }

  function handleNumberClick(event) {
    const button = event.target.closest("button[data-number]");
    if (!button) return;
    const value = Number(button.dataset.number);
    if (selected.includes(value)) {
      selected = selected.filter(function (candidate) { return candidate !== value; });
      statusNode.textContent = text.selectionChanged;
    } else if (selected.length >= 6) {
      statusNode.textContent = text.seventhNumberWarning;
      return;
    } else {
      selected = selected.concat(value).sort(function (a, b) { return a - b; });
      statusNode.textContent = selected.length === 6 ? text.selectionReady : text.selectionChanged;
    }
    updateSelection();
    statusNode.textContent =
      selected.length === 6 ? text.selectionReady : text.selectionChanged;
  }

  function secureRandomBelow(limit) {
    const range = 0x100000000;
    const ceiling = range - (range % limit);
    const value = new Uint32Array(1);
    do {
      window.crypto.getRandomValues(value);
    } while (value[0] >= ceiling);
    return value[0] % limit;
  }

  function chooseRandom() {
    const picked = new Set();
    while (picked.size < 6) picked.add(secureRandomBelow(49) + 1);
    selected = Array.from(picked).sort(function (a, b) { return a - b; });
    updateSelection();
    statusNode.textContent = text.selectionReady;
  }

  function clearSelection() {
    selected = [];
    updateSelection();
    statusNode.textContent = text.selectionCleared;
  }

  function metric(label, value, className) {
    const card = el("div", "metric");
    card.append(
      el("span", "metric-label", label),
      el("span", "metric-value" + (className ? " " + className : ""), value)
    );
    return card;
  }

  function appendTable(parent, headers, rows, numericColumns) {
    const wrap = el("div", "table-wrap");
    const table = el("table");
    const head = el("thead");
    const headerRow = el("tr");
    headers.forEach(function (header, index) {
      const cell = el("th", numericColumns.includes(index) ? "numeric" : "", header);
      cell.scope = "col";
      headerRow.append(cell);
    });
    head.append(headerRow);
    table.append(head);
    const body = el("tbody");
    rows.forEach(function (row) {
      const tr = el("tr");
      row.forEach(function (value, index) {
        tr.append(el("td", numericColumns.includes(index) ? "numeric" : "", value));
      });
      body.append(tr);
    });
    table.append(body);
    wrap.append(table);
    parent.append(wrap);
  }

  function renderResults(result) {
    const section = el("section", "results-section");
    section.setAttribute("aria-labelledby", "results-title");
    const heading = el("h2", "", text.resultsTitle);
    heading.id = "results-title";
    section.append(heading);
    section.append(
      el("p", "number-list results-numbers", format(text.selectedNumbersLine, { numbers: selected.join(text.listSeparator) })),
      el("p", "muted", format(text.drawCountLine, { count: integerFormat.format(draws.length) }))
    );

    const bestValue = result.bestTier === null
      ? text.noPrize
      : format(text.bestResultWithDraw, {
          tier: text.tierNames[result.bestTier - 1],
          drawNo: result.bestDraw[0],
          date: dateLabel(result.bestDraw[1])
        });
    const best = el("section", "panel result-card");
    best.append(
      el("h3", "", text.bestResultLabel),
      el("p", "metric-value", bestValue)
    );
    section.append(best);

    const hitRows = result.hits.map(function (hits, index) {
      return [
        text.tierNames[index],
        integerFormat.format(hits),
        number(result.expectedHits[index], 4)
      ];
    });
    const hitCard = el("section", "panel result-card");
    hitCard.append(el("h3", "", text.hitCountTitle));
    appendTable(hitCard, [text.tierHeader, text.hitsHeader, text.expectedHeader], hitRows, [1, 2]);
    section.append(hitCard);

    const history = el("section", "panel result-card");
    history.append(el("h3", "", text.pastFiveTitle));
    history.append(el("p", "muted", format(text.pastFiveSummary, {
      count: integerFormat.format(result.fivePlus.length)
    })));
    if (result.fivePlus.length) {
      const rows = result.fivePlus.map(function (entry) {
        return [
          entry.draw[0],
          dateLabel(entry.draw[1]),
          integerFormat.format(entry.mainHits),
          entry.draw[3] && selected.includes(entry.draw[3]) ? text.specialMatched : text.dash,
          entry.tier ? text.tierNames[entry.tier - 1] : text.dash
        ];
      });
      appendTable(
        history,
        [text.drawHeader, text.dateHeader, text.matchedHeader, text.specialMatched, text.tierHeaderResult],
        rows,
        [2]
      );
    } else {
      history.append(el("p", "muted", text.pastFiveEmpty));
    }
    section.append(history);

    const exact = el("section", "panel result-card");
    exact.append(el("h3", "", text.exactTitle));
    exact.append(el("p", "", result.exactMatches.length
      ? format(text.exactCount, { count: integerFormat.format(result.exactMatches.length) })
      : text.exactNone));
    if (result.exactMatches.length) {
      exact.append(el("p", "muted", result.exactMatches.map(function (draw) {
        return format(text.exactDrawLine, {
          drawNo: draw[0],
          date: dateLabel(draw[1])
        });
      }).join(text.listSeparator)));
    }
    exact.append(el("p", "muted", text.independentOdds));
    section.append(exact);

    const more = el("details", "panel result-more");
    more.append(el("summary", "", text.resultAdditionalSummary));

    const netClass = result.net > 0 ? "positive" : result.net < 0 ? "negative" : "";
    const financial = el("section", "result-card");
    financial.append(el("h3", "", text.financialTitle));
    const financialMetrics = el("div", "metric-grid");
    financialMetrics.append(
      metric(text.spendLabel, money(result.spent)),
      metric(text.wonLabel, money(result.won)),
      metric(text.netLabel, money(result.net), netClass),
      metric(text.returnLabel, number(result.returnPercent, 2) + text.percentageSuffix),
      metric(text.drawsPerYearLabel, integerFormat.format(result.drawsPerYear)),
      metric(text.yearsAnyLabel, result.expectedYearsAny === null
        ? text.dash : number(result.expectedYearsAny, 2) + text.yearsSuffix),
      metric(text.yearsFirstLabel, result.expectedYearsFirst === null
        ? text.dash : number(result.expectedYearsFirst, 2) + text.yearsSuffix)
    );
    financial.append(financialMetrics);
    more.append(financial);

    const expected = el("section", "result-card");
    expected.append(el("h3", "", text.expectedReturnTitle));
    const expectedMetrics = el("div", "metric-grid");
    expectedMetrics.append(
      metric(text.expectedReturnLabel, decimalMoney(result.expectedReturn)),
      metric(text.expectedReturnPercentLabel, number(result.expectedReturnPercent, 2) + text.percentageSuffix)
    );
    expected.append(expectedMetrics, el("p", "muted", text.expectedDividendBasis));
    const expectedRows = result.expectedReturnByTier.map(function (contribution, index) {
      const dividend = result.averageDividends[index] === undefined
        ? result.fixedDividends[index - 3]
        : result.averageDividends[index];
      return [
        text.tierNames[index],
        format(text.probabilityPerOne, {
          denominator: integerFormat.format(Math.round(1 / result.odds[index]))
        }),
        decimalMoney(dividend),
        integerFormat.format(result.averageSampleCounts[index]),
        decimalMoney(contribution)
      ];
    });
    expectedRows.push([
      text.expectedTotalLabel,
      "",
      "",
      "",
      decimalMoney(result.expectedReturn)
    ]);
    appendTable(
      expected,
      [text.tierHeader, text.expectedProbabilityHeader,
        text.dividendBasisHeader, text.expectedSampleHeader,
        text.expectedContributionHeader],
      expectedRows,
      [1, 2, 3, 4]
    );
    more.append(expected);

    const repeatStats = result.stats;
    const repeatLine = format(text.repeatsLine, {
      repeatCount: integerFormat.format(repeatStats.exact_repeat_combination_count),
      maxOverlap: repeatStats.closest_pair.shared_main_numbers
    });
    const repeatSection = el("section", "result-card");
    repeatSection.append(
      el("h3", "", text.repeatNoteTitle),
      el("p", "muted", repeatLine)
    );
    more.append(repeatSection);
    section.append(more);

    resultsNode.replaceChildren(section);
    heading.tabIndex = -1;
    heading.focus();
  }

  function showResults() {
    if (selected.length !== 6) {
      statusNode.textContent = text.analyzeError;
      return;
    }
    try {
      renderResults(analyzeTicket(selected, draws, siteStats));
    } catch (error) {
      resultsNode.replaceChildren(el("p", "status", text.loadError));
    }
  }

  function validatePayload(payload) {
    if (!payload || !Array.isArray(payload.draws) || !payload.stats) {
      throw new Error("Invalid draw payload");
    }
    if (payload.draws.some(function (draw) {
      return !Array.isArray(draw) || draw.length !== 8 ||
        !Array.isArray(draw[2]) || draw[2].length !== 6 ||
        !Array.isArray(draw[6]) || draw[6].length !== 7 ||
        !Array.isArray(draw[7]) || draw[7].length !== 7;
    })) {
      throw new Error("Invalid draw row");
    }
  }

  createPage();
  fetch("./data.min.json")
    .then(function (response) {
      if (!response.ok) throw new Error("Data request failed");
      return response.json();
    })
    .then(function (payload) {
      validatePayload(payload);
      draws = payload.draws;
      siteStats = payload.stats;
      root.setAttribute("aria-busy", "false");
    })
    .catch(function () {
      root.setAttribute("aria-busy", "false");
      statusNode.textContent = text.loadError;
    });
}());
