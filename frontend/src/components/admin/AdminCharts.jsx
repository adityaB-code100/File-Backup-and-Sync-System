import React, { useState } from 'react';

export const formatBytes = (bytes) => {
  if (!bytes || bytes <= 0) return '0 B';
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.min(Math.floor(Math.log(bytes) / Math.log(k)), sizes.length - 1);
  return `${parseFloat((bytes / Math.pow(k, i)).toFixed(2))} ${sizes[i]}`;
};

export const formatShortDate = (isoDate) => {
  if (!isoDate) return '';
  const parts = String(isoDate).split('-');
  if (parts.length !== 3) return isoDate;
  return `${parts[1]}/${parts[2]}`;
};

/**
 * Clean dependency-free SVG Bar / Area chart for time-series data.
 */
export const SeriesBarChart = ({
  data = [],
  valueKey = 'count',
  color = '#6366f1',
  formatValue = (v) => String(v),
  emptyText = 'No activity recorded in this period.',
  height = 170,
}) => {
  const [hoverIdx, setHoverIdx] = useState(null);
  const values = data.map((d) => Number(d[valueKey] || 0));
  const maxVal = Math.max(...values, 0);

  if (!data.length || maxVal === 0) {
    return (
      <div className="admin-chart-empty" style={{ height }}>
        <span>{emptyText}</span>
      </div>
    );
  }

  const width = 560;
  const padL = 10;
  const padR = 10;
  const padT = 18;
  const padB = 26;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const step = plotW / data.length;
  const barW = Math.max(8, Math.min(26, step * 0.58));

  return (
    <div style={{ position: 'relative', width: '100%' }}>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: '100%', height: 'auto', display: 'block', overflow: 'visible' }}
      >
        {/* Subtle horizontal baseline grid */}
        {[0, 0.5, 1].map((ratio, idx) => {
          const y = padT + plotH * (1 - ratio);
          return (
            <line
              key={idx}
              x1={padL}
              x2={width - padR}
              y1={y}
              y2={y}
              stroke="var(--border-color)"
              strokeDasharray={ratio > 0 ? '3 4' : undefined}
              strokeWidth="1"
            />
          );
        })}

        {data.map((d, idx) => {
          const val = Number(d[valueKey] || 0);
          const barH = maxVal > 0 ? Math.max(val > 0 ? 4 : 0, (val / maxVal) * plotH) : 0;
          const x = padL + idx * step + (step - barW) / 2;
          const y = padT + plotH - barH;
          const isHover = hoverIdx === idx;

          return (
            <g
              key={d.date || idx}
              onMouseEnter={() => setHoverIdx(idx)}
              onMouseLeave={() => setHoverIdx(null)}
              style={{ cursor: 'pointer' }}
            >
              <rect
                x={x}
                y={y}
                width={barW}
                height={barH}
                rx={4}
                fill={color}
                opacity={hoverIdx === null || isHover ? 0.92 : 0.45}
              />
              {(idx % 2 === 0 || idx === data.length - 1) && (
                <text
                  x={x + barW / 2}
                  y={height - 6}
                  textAnchor="middle"
                  fontSize="10"
                  fill="var(--text-dim)"
                >
                  {formatShortDate(d.date)}
                </text>
              )}
            </g>
          );
        })}
      </svg>

      {hoverIdx !== null && data[hoverIdx] && (
        <div className="admin-chart-tooltip">
          <strong>{data[hoverIdx].date}</strong>: {formatValue(Number(data[hoverIdx][valueKey] || 0))}
        </div>
      )}
    </div>
  );
};

/**
 * Grouped bar chart comparing multiple series (e.g. uploads vs downloads vs errors).
 */
export const MultiBarChart = ({
  data = [],
  series = [
    { key: 'uploads', label: 'Uploads', color: '#3b82f6' },
    { key: 'downloads', label: 'Downloads', color: '#10b981' },
    { key: 'failures', label: 'Failed/Conflict', color: '#f43f5e' },
  ],
  emptyText = 'No synchronization events recorded in this period.',
  height = 175,
}) => {
  const [hoverIdx, setHoverIdx] = useState(null);
  const allVals = [];
  data.forEach((d) => series.forEach((s) => allVals.push(Number(d[s.key] || 0))));
  const maxVal = Math.max(...allVals, 0);

  if (!data.length || maxVal === 0) {
    return (
      <div className="admin-chart-empty" style={{ height }}>
        <span>{emptyText}</span>
      </div>
    );
  }

  const width = 560;
  const padL = 10;
  const padR = 10;
  const padT = 16;
  const padB = 26;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const groupW = plotW / data.length;
  const subW = Math.max(3, Math.min(9, (groupW * 0.72) / series.length));

  return (
    <div style={{ position: 'relative', width: '100%' }}>
      <div style={{ display: 'flex', gap: 14, marginBottom: 6, flexWrap: 'wrap' }}>
        {series.map((s) => (
          <span key={s.key} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: '0.75rem', color: 'var(--text-muted)' }}>
            <span style={{ width: 9, height: 9, borderRadius: 2, background: s.color }} />
            {s.label}
          </span>
        ))}
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} style={{ width: '100%', height: 'auto', display: 'block' }}>
        <line x1={padL} x2={width - padR} y1={padT + plotH} y2={padT + plotH} stroke="var(--border-color)" strokeWidth="1" />
        <line x1={padL} x2={width - padR} y1={padT + plotH * 0.5} y2={padT + plotH * 0.5} stroke="var(--border-color)" strokeDasharray="3 4" strokeWidth="1" />

        {data.map((d, idx) => {
          const totalGroupBarsW = subW * series.length + (series.length - 1) * 2;
          const startX = padL + idx * groupW + (groupW - totalGroupBarsW) / 2;
          return (
            <g
              key={d.date || idx}
              onMouseEnter={() => setHoverIdx(idx)}
              onMouseLeave={() => setHoverIdx(null)}
              style={{ cursor: 'pointer' }}
            >
              {series.map((s, sIdx) => {
                const v = Number(d[s.key] || 0);
                const barH = v > 0 ? Math.max(4, (v / maxVal) * plotH) : 0;
                const bx = startX + sIdx * (subW + 2);
                const by = padT + plotH - barH;
                return (
                  <rect
                    key={s.key}
                    x={bx}
                    y={by}
                    width={subW}
                    height={barH}
                    rx={2}
                    fill={s.color}
                    opacity={hoverIdx === null || hoverIdx === idx ? 0.92 : 0.4}
                  />
                );
              })}
              {(idx % 2 === 0 || idx === data.length - 1) && (
                <text
                  x={padL + idx * groupW + groupW / 2}
                  y={height - 6}
                  textAnchor="middle"
                  fontSize="10"
                  fill="var(--text-dim)"
                >
                  {formatShortDate(d.date)}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      {hoverIdx !== null && data[hoverIdx] && (
        <div className="admin-chart-tooltip">
          <strong>{data[hoverIdx].date}</strong> —{' '}
          {series.map((s) => `${s.label}: ${data[hoverIdx][s.key] || 0}`).join(' · ')}
        </div>
      )}
    </div>
  );
};
