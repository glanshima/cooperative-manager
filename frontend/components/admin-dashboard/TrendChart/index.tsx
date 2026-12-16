import type { DashboardCashflow } from "@/lib/api";
import { formatMoney } from "@/components/deductions/labels";

import styles from "./TrendChart.module.css";

const WIDTH = 700;
const HEIGHT = 260;
const LEFT = 76;
const RIGHT = 16;
const TOP = 18;
const BASE = 214;
const PLOT_HEIGHT = BASE - TOP;
const BAR_WIDTH = 24;
const BAR_GAP = 5;

export default function TrendChart({ trend }: { trend: DashboardCashflow }) {
  const series = [
    trend.savings ? { key: "savings", label: "Savings", values: trend.savings, color: "#026aa7" } : null,
    trend.repayments
      ? { key: "repayments", label: "Verified repayments", values: trend.repayments, color: "#15803d" }
      : null,
  ].filter((item): item is NonNullable<typeof item> => item !== null);

  const peak = Math.max(0, ...series.flatMap((item) => item.values.map(Number)));
  const count = trend.labels.length;
  const plotWidth = WIDTH - LEFT - RIGHT;
  const slot = plotWidth / Math.max(count, 1);
  const block = series.length * BAR_WIDTH + Math.max(series.length - 1, 0) * BAR_GAP;

  if (!peak || !count) {
    return <p className={styles.empty}>No savings or verified repayments in this period.</p>;
  }

  return (
    <>
      <div className={styles.legend}>
        {series.map((item) => (
          <span key={item.key} className={styles.legendItem}>
            <span className={styles.swatch} style={{ background: item.color }} aria-hidden="true" />
            {item.label}
          </span>
        ))}
      </div>
      <div className={styles.chartScroll}>
        <svg
          className={styles.chart}
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="img"
          aria-label={
            trend.granularity === "month" && trend.labels.length === 6
              ? "Monthly savings and verified repayments over the last six months"
              : `${trend.granularity} cashflow comparing savings and verified repayments`
          }
        >
          {[0, 0.5, 1].map((fraction) => {
            const y = BASE - PLOT_HEIGHT * fraction;
            const value = peak * fraction;
            return (
              <g key={fraction}>
                <line x1={LEFT} y1={y} x2={WIDTH - RIGHT} y2={y} className={styles.gridLine} />
                <text x={LEFT - 8} y={y + 4} textAnchor="end" className={styles.axisLabel}>
                  ₦{formatMoney(value)}
                </text>
              </g>
            );
          })}
          {trend.labels.map((label, position) => {
            const slotStart = LEFT + position * slot;
            const blockStart = slotStart + (slot - block) / 2;
            return (
              <g key={`${label}-${position}`}>
                {series.map((item, index) => {
                  const value = Number(item.values[position] ?? 0);
                  const height = (value / peak) * PLOT_HEIGHT;
                  return (
                    <rect
                      key={item.key}
                      x={blockStart + index * (BAR_WIDTH + BAR_GAP)}
                      y={BASE - height}
                      width={BAR_WIDTH}
                      height={Math.max(height, value ? 1 : 0)}
                      rx="3"
                      fill={item.color}
                    >
                      <title>{`${label} · ${item.label}: ₦${formatMoney(value)}`}</title>
                    </rect>
                  );
                })}
                <text x={slotStart + slot / 2} y={BASE + 20} textAnchor="middle" className={styles.axisLabel}>
                  {label}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
      <div className={styles.visuallyHidden}>
        <table>
          <caption>Cashflow by {trend.granularity}</caption>
          <thead>
            <tr>
              <th scope="col">Period</th>
              {series.map((item) => <th key={item.key} scope="col">{item.label}</th>)}
            </tr>
          </thead>
          <tbody>
            {trend.labels.map((label, position) => (
              <tr key={`${label}-${position}`}>
                <th scope="row">{label}</th>
                {series.map((item) => (
                  <td key={item.key}>₦{formatMoney(item.values[position] ?? 0)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
