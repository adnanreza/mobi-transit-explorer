import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { WeatherModelBlock } from "@/components/story/WeatherModelBlock";
import { forecast } from "@/data";

describe("WeatherModelBlock", () => {
  it("renders a prediction from the grid for the default day", () => {
    render(<WeatherModelBlock />);

    const expected = forecast.grid[6][1][forecast.tempBandsC.indexOf(22)][0];
    expect(
      screen.getByText(`≈ ${expected.toLocaleString("en-CA")}`),
    ).toBeInTheDocument();
  });

  it("more rain never increases the prediction", async () => {
    const user = userEvent.setup();
    render(<WeatherModelBlock />);

    const dry = forecast.grid[6][1][forecast.tempBandsC.indexOf(22)][0];
    await user.click(screen.getByRole("combobox", { name: "Rain" }));
    await user.click(await screen.findByRole("option", { name: "Pouring (25 mm)" }));
    const pouring = forecast.grid[6][1][forecast.tempBandsC.indexOf(22)][3];

    expect(pouring).toBeLessThanOrEqual(dry);
    expect(
      screen.getByText(`≈ ${pouring.toLocaleString("en-CA")}`),
    ).toBeInTheDocument();
  });

  it("shows the honest model card", () => {
    render(<WeatherModelBlock />);

    expect(screen.getByText(/not causal claims/)).toBeInTheDocument();
    expect(screen.getByText(/at \d{4} ridership levels/)).toBeInTheDocument();
    expect(screen.queryByText(/seasonal-naive|network size/)).not.toBeInTheDocument();
  });

  it("states the yearly grading and its scores from the artifact", () => {
    const { container } = render(<WeatherModelBlock />);
    const text = (container.textContent ?? "").replace(/\s+/g, " ");
    const { years, holdout, last12Months } = forecast.modelCard.evaluation;
    const fmt = (n: number) => n.toLocaleString("en-CA");

    expect(text).toContain("no day is scored by a model that saw it");
    for (const row of years) {
      const through = Number(row.trainRange.slice(-10, -6));
      expect(through).toBe(row.year - 1);
      expect(text).toMatch(
        new RegExp(`${row.year} (was predicted by a model|by one) trained on ${fmt(row.nTrain)} days through ${through}`),
      );
    }
    expect(text).toContain("A year joins training once the data reaches the January after it.");
    expect(text).toContain(`Over all ${fmt(holdout.n)} scored days`);
    expect(text).toContain(`it misses by ${fmt(holdout.model.mae)} trips a day on average`);
    expect(text).toContain(`R² is ${holdout.model.r2}`);
    // the signed error, whichever way it leans
    const side = holdout.model.bias > 0 ? "high" : "low";
    expect(text).toContain(`It runs ${side}: its predictions average ${fmt(Math.abs(holdout.model.bias))} trips a day`);
    // both yardsticks, named in plain words
    expect(text).toContain(
      `the average for the same month and day type (weekday or weekend) over the training years misses by ${fmt(holdout.yardsticks.multiYearAverage.mae)}`,
    );
    expect(text).toContain(
      `the same month and day type last year by ${fmt(holdout.yardsticks.sameMonthLastYear.mae)}`,
    );
    expect(text).toContain(`it misses by ${fmt(last12Months.model.mae)} a day on average`);
    expect(text).toContain(
      `the yardsticks miss by ${fmt(last12Months.yardsticks.multiYearAverage.mae)} (the average) and ${fmt(last12Months.yardsticks.sameMonthLastYear.mae)} (last year)`,
    );
    // the day picker's numbers come from a different model, and it says so
    expect(text).toContain("The predictions above come from a separate model, refit on all data");
    expect(text).toContain("It is not the one graded above.");
  });
});
