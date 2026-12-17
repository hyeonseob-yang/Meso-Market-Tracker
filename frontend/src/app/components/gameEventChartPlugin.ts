import type { ChartType, Plugin } from "chart.js";

import type { Period } from "./gameEventLanes";

// The price chart's plotting area: px from the canvas's left edge, and the x-axis range in ms.
export type ChartLayout = { left: number; width: number; min: number; max: number };

export type GameEventPluginOptions = {
  maintenances?: Period[];
  onLayout?: (layout: ChartLayout) => void;
};

declare module "chart.js" {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  interface PluginOptionsByType<TType extends ChartType> {
    gameEvents?: GameEventPluginOptions;
  }
}

const MAINTENANCE_COLOR = "rgba(220, 38, 38, 0.3)";
const MAINTENANCE_LABEL = "Maintenance";
const MIN_MARKER_PX = 1;

// An empty dataset that only provides the legend entry; hiding it hides the Maintenance markers.
export const maintenanceLegendDataset = {
  label: MAINTENANCE_LABEL,
  data: [],
  backgroundColor: MAINTENANCE_COLOR,
  borderColor: MAINTENANCE_COLOR,
};

// Draws Maintenances as thin markers behind the lines, and reports the plotting area
// so the Game Event strip can share the x-axis. Plugin options are not scriptable,
// so onLayout is passed through as a plain function.
export const gameEventPlugin: Plugin<"line", GameEventPluginOptions> = {
  id: "gameEvents",
  afterLayout(chart, _args, options) {
    const x = chart.scales.x;
    options.onLayout?.({ left: chart.chartArea.left, width: chart.chartArea.width, min: x.min, max: x.max });
  },
  beforeDatasetsDraw(chart, _args, options) {
    const { ctx, chartArea } = chart;
    const x = chart.scales.x;
    const legendIndex = chart.data.datasets.findIndex((d) => d.label === MAINTENANCE_LABEL);
    if (legendIndex !== -1 && !chart.isDatasetVisible(legendIndex)) return;
    ctx.save();
    ctx.beginPath();
    ctx.rect(chartArea.left, chartArea.top, chartArea.width, chartArea.height);
    ctx.clip();
    ctx.fillStyle = MAINTENANCE_COLOR;
    for (const { start, end } of options.maintenances ?? []) {
      if (end < x.min || start > x.max) continue;
      const from = x.getPixelForValue(start);
      const width = Math.max(x.getPixelForValue(end) - from, MIN_MARKER_PX);
      ctx.fillRect(from, chartArea.top, width, chartArea.height);
    }
    ctx.restore();
  },
};
