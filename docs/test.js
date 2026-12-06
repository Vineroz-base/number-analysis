(function () {
  "use strict";
  const text = window.APP_STRINGS["zh-HK"];
  const title = document.getElementById("test-title");
  const result = document.getElementById("test-result");
  const caseList = document.getElementById("test-cases");
  title.textContent = text.logicTestTitle;

  fetch("./data.min.json")
    .then(function (response) {
      if (!response.ok) throw new Error(text.logicTestMissingDraw);
      return response.json();
    })
    .then(function (payload) {
      const knownDraw = payload.draws.find(function (draw) {
        return draw[0] === "26/127";
      });
      if (!knownDraw) throw new Error(text.logicTestMissingDraw);
      const main = knownDraw[2];
      const special = knownDraw[3];
      const unavailable = Array.from({ length: 49 }, function (_, index) {
        return index + 1;
      }).filter(function (number) {
        return !main.includes(number) && number !== special;
      });
      const cases = [
        main.slice(),
        main.slice(0, 5).concat(special),
        main.slice(0, 5).concat(unavailable[0]),
        main.slice(0, 4).concat(special, unavailable[0]),
        main.slice(0, 4).concat(unavailable[0], unavailable[1]),
        main.slice(0, 3).concat(special, unavailable[0], unavailable[1]),
        main.slice(0, 3).concat(unavailable[0], unavailable[1], unavailable[2]),
        main.slice(0, 2).concat(special, unavailable[0], unavailable[1], unavailable[2])
      ];
      const logic = window.NumberAnalysisLogic;
      const errors = [];
      const expectedColors = ["red", "blue", "green"];
      for (let number = 1; number <= 49; number += 1) {
        if (logic.ballColor(number) !== expectedColors[(number - 1) % 3]) {
          errors.push(text.ballColorFailure.replace("{number}", number));
          break;
        }
      }
      const colorTestCase = document.createElement("li");
      colorTestCase.textContent = text.ballColorTestCase;
      caseList.append(colorTestCase);
      cases.forEach(function (ticket, index) {
        const actual = logic.tierFor(ticket, knownDraw);
        const expected = index < 7 ? index + 1 : null;
        const line = document.createElement("li");
        line.textContent = text.logicTestCaseLine
          .replace("{label}", text.logicTestCaseNames[index])
          .replace("{numbers}", ticket.join(text.listSeparator));
        caseList.append(line);
        if (actual !== expected) {
          errors.push(text.logicTestFailureDetail
            .replace("{caseName}", text.logicTestCaseNames[index])
            .replace("{actual}", actual === null ? text.dash : actual));
        }
      });
      const analysis = logic.analyzeTicket(
        main,
        payload.draws,
        payload.stats,
        Date.UTC(2026, 11, 6)
      );
      for (let tierIndex = 0; tierIndex < 3; tierIndex += 1) {
        const payouts = payload.draws
          .filter(function (draw) {
            return draw[4] === 10 &&
              draw[6][tierIndex] !== 0 &&
              draw[7][tierIndex] !== 0;
          })
          .map(function (draw) { return draw[6][tierIndex]; });
        const expectedAverage = payouts.reduce(function (sum, value) {
          return sum + value;
        }, 0) / payouts.length;
        if (analysis.averageSampleCounts[tierIndex] !== payouts.length ||
            Math.abs(analysis.averageDividends[tierIndex] - expectedAverage) > 1e-8) {
          errors.push(text.expectedAverageFailure.replace(
            "{tier}", text.tierNames[tierIndex]
          ));
        }
      }
      if (Math.abs(
        analysis.expectedReturn -
        analysis.expectedReturnByTier.reduce(function (sum, value) {
          return sum + value;
        }, 0)
      ) > 1e-10) {
        errors.push(text.expectedReturnBreakdownFailure);
      }
      const averageTestCase = document.createElement("li");
      averageTestCase.textContent = text.expectedAverageTestCase;
      caseList.append(averageTestCase);
      if (errors.length) {
        result.textContent = text.logicTestFailed.replace("{details}", errors.join(text.listSeparator));
        result.setAttribute("data-result", "fail");
      } else {
        result.textContent = text.logicTestPassed;
        result.setAttribute("data-result", "pass");
      }
    })
    .catch(function () {
      result.textContent = text.logicTestFailed.replace("{details}", text.logicTestLoadError);
      result.setAttribute("data-result", "fail");
    });
}());
