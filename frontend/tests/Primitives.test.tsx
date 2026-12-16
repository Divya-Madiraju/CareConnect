import { render, screen } from "@testing-library/react";
import { AdvisoryNotice, MetricCard, StatusBadge } from "../src/components/ui/Primitives";

describe("UI Primitives", () => {
  it("renders MetricCard, StatusBadge, and AdvisoryNotice", () => {
    render(
      <div>
        <StatusBadge variant="success">Verified</StatusBadge>
        <MetricCard label="Bed Occupancy" value="84%" hint="Across 4 wards" tone="warning" />
        <AdvisoryNotice title="Clinical Oversight" message="Clinician review required." />
      </div>
    );

    expect(screen.getByText("Verified")).toBeInTheDocument();
    expect(screen.getByText("Bed Occupancy")).toBeInTheDocument();
    expect(screen.getByText("84%")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("Clinician review required.");
  });
});
