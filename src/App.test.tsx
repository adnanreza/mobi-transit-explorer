import { render, screen } from "@testing-library/react";
import App from "@/App";

describe("App", () => {
  it("renders the app shell", () => {
    render(<App />);

    expect(
      screen.getByText("How bike share extends transit in Vancouver"),
    ).toBeInTheDocument();
    expect(screen.getByText(/A data product by Adnan Reza/)).toBeInTheDocument();
  });

  it("describes the map as the overview counts it", () => {
    // "Active" on the overview includes stations Mobi has dropped, so the
    // map's description does not call only the listed ones active.
    render(<App />);

    expect(
      screen.getByText(
        "Every station with trips in the last 12 months. Open circles are stations Mobi " +
          "has since dropped, shown where it last listed them. Explore trailing-12-month " +
          "metrics and each station's transit connector profile.",
      ),
    ).toBeInTheDocument();
  });

  it("renders the title", () => {
    render(<App />);

    expect(
      screen.getByRole("heading", { name: "Mobi Transit Explorer" }),
    ).toBeInTheDocument();
  });

  it("renders the nav items", () => {
    render(<App />);

    for (const item of ["Overview", "Nine years", "Forecast", "Flows", "Map", "Signals", "Requests", "Methodology"]) {
      expect(screen.getByRole("link", { name: item })).toBeInTheDocument();
    }
  });

  it("targets the correct sections from nav links", () => {
    render(<App />);

    for (const [label, href] of [
      ["Overview", "#overview"],
      ["Nine years", "#story"],
      ["Forecast", "#forecast"],
      ["Flows", "#flows"],
      ["Map", "#map"],
      ["Signals", "#opportunities"],
      ["Requests", "#requests"],
      ["Methodology", "#methodology"],
    ]) {
      expect(screen.getByRole("link", { name: label })).toHaveAttribute(
        "href",
        href,
      );
      expect(document.querySelector(href)).toBeInTheDocument();
    }
  });

  it("renders key accessible controls and buttons", async () => {
    render(<App />);

    expect(screen.getByRole("link", { name: "Skip to content" })).toHaveAttribute(
      "href",
      "#main-content",
    );
    // The map section loads as its own file after first paint (spec 051).
    // A cold test worker can take seconds to transform that file, so wait
    // well past findBy's one-second default.
    expect(
      await screen.findByRole("button", { name: "Reset filters" }, { timeout: 20_000 }),
    ).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Year" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Transit distance" })).toBeInTheDocument();
  });

  it("renders important section headings", () => {
    render(<App />);

    for (const heading of ["Overview", "Nine years", "Forecast", "Flows", "Map", "Signals to validate", "Personal requests", "Methodology"]) {
      expect(screen.getByRole("heading", { name: heading })).toBeInTheDocument();
    }
  });
});
