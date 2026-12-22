import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { analyticsApi } from "@/api/endpoints";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { MONTH_OPTIONS, YEAR_OPTIONS } from "@/lib/utils";
import type { BalanceLedger } from "@/types/api";

export function AnalyticsPage() {
  const today = new Date();
  const [month, setMonth] = useState(today.getMonth() + 1);
  const [year, setYear] = useState(today.getFullYear());
  const [rows, setRows] = useState<BalanceLedger[]>([]);

  useEffect(() => {
    analyticsApi
      .balanceLedger(month, year)
      .then(setRows)
      .catch((error) => toast.error(errorMessage(error)));
  }, [month, year]);

  const topWorkloads = useMemo(
    () =>
      rows
        .slice()
        .sort((a, b) => b.workload_score - a.workload_score)
        .slice(0, 12)
        .map((row) => ({ ...row, name: row.doctor_name.replace("Dr. ", "") })),
    [rows]
  );

  return (
    <div>
      <PageHeader
        eyebrow="Monthly report"
        title="Workload analytics"
        actions={
          <div className="flex items-center gap-2">
            <Select aria-label="Month" className="w-36" value={month} onChange={(event) => setMonth(Number(event.target.value))}>
              {MONTH_OPTIONS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </Select>
            <Select aria-label="Year" className="w-28" value={year} onChange={(event) => setYear(Number(event.target.value))}>
              {YEAR_OPTIONS.map((y) => (
                <option key={y} value={y}>
                  {y}
                </option>
              ))}
            </Select>
          </div>
        }
      />

      <section className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Weighted workload</CardTitle><p className="text-xs text-muted-foreground">Highest weighted totals · Up to 12 doctors</p>
          </CardHeader>
          <CardContent className="h-96">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={topWorkloads}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.18)" />
                <XAxis dataKey="name" stroke="var(--faint)" tick={{ fontSize: 11 }} interval="preserveStartEnd" tickFormatter={(v:string)=>v.split(" ")[0]} height={40} />
                <YAxis stroke="var(--faint)" />
                <Tooltip contentStyle={{ background: "var(--panel)", border: "1px solid rgba(148,163,184,0.24)", borderRadius: 8 }} />
                <Bar isAnimationActive={false} name="Weighted workload" dataKey="workload_score" fill="#0caa96" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Fairness scores</CardTitle><p className="text-xs text-muted-foreground">Same group, ranked by workload · Scale of 0–100</p>
          </CardHeader>
          <CardContent className="h-96">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={topWorkloads}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.18)" />
                <XAxis dataKey="name" stroke="var(--faint)" tick={{fontSize:11}} tickFormatter={(v:string)=>v.split(" ")[0]} />
                <YAxis stroke="var(--faint)" domain={[0, 100]} />
                <Tooltip contentStyle={{ background: "var(--panel)", border: "1px solid rgba(148,163,184,0.24)", borderRadius: 8 }} />
                <Line isAnimationActive={false} type="monotone" name="Fairness" dataKey="fairness_score" stroke="#6284e7" strokeWidth={3} dot={{ r: 3 }} />
              </LineChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </section>

      <section className="mt-6">
        <Card>
          <CardHeader>
            <CardTitle>Balance ledger</CardTitle><p className="text-xs text-muted-foreground">Night shifts are included in each service total. Contract hours and missed duties are not configured.</p>
          </CardHeader>
          <CardContent>
            <div className="overflow-x-auto">
              <table className="ledger w-full min-w-[980px] text-sm">
                <thead className="text-left text-muted-foreground">
                  <tr>
                    <th className="border-b p-3 font-medium">Doctor</th>
                    <th className="border-b p-3 font-medium">Emergency</th>
                    <th className="border-b p-3 font-medium">Indoor</th>
                    <th className="border-b p-3 font-medium">Outdoor</th>
                    <th className="border-b p-3 font-medium">Night</th>
                    <th className="border-b p-3 font-medium">Total</th>
                    <th className="border-b p-3 font-medium">Extra</th>
                    <th className="border-b p-3 font-medium">Missed</th>
                    <th className="border-b p-3 font-medium">Overtime</th>
                    <th className="border-b p-3 font-medium">Fairness</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr key={row.doctor_id} className="hover:bg-secondary/40">
                      <td data-label="Doctor" className="border-b p-3 font-semibold">{row.doctor_name}</td>
                      <td data-label="Emergency" className="border-b p-3">{row.emergency_count}</td>
                      <td data-label="Indoor" className="border-b p-3">{row.indoor_count}</td>
                      <td data-label="Outdoor" className="border-b p-3">{row.outdoor_count}</td>
                      <td data-label="Night" className="border-b p-3">{row.night_count}</td>
                      <td data-label="Total" className="border-b p-3">{row.total_duties}</td>
                      <td data-label="Extra" className="border-b p-3">
                        <Badge variant={row.extra_duties > 0 ? "warning" : "secondary"}>{row.extra_duties}</Badge>
                      </td>
                      <td data-label="Missed" className="border-b p-3">{row.missed_duties}</td>
                      <td data-label="Overtime" className="border-b p-3">{row.overtime_hours}</td>
                      <td data-label="Fairness" className="border-b p-3">{row.fairness_score}</td>
                    </tr>
                  ))}
                  {!rows.length ? (
                    <tr>
                      <td className="p-8 text-center text-muted-foreground" colSpan={10}>
                        No ledger rows for this month
                      </td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
