# The Overview's words for the District's own documents.
# Read by web/app.js bondScheduleHTML() (bs_*) and by Totals by Year for the years the District itself forecast (trend_*):
# the note under the chart, and the tooltip on each forecast figure's link to the meeting it was presented at.
# The debt schedule panel shows only where its JSON was built and its title below is set; with no file, nothing shows,
# not even the heading. The forecast's note shows only where the forecast file was built and its moment is on file.

<!-- block: trend_presented_note -->
These years are the District's own forecast, presented at its Committee of the Whole meeting on {{date}}. This is a forecast, not a budget. The District's slide puts revenue growth at 2.2% a year. That rate fits a start from the 2026–27 form's $301.4M, which counts borrowing and transfers. This site leaves those out of income, so its 2026–27 figure is lower and the first rise looks steeper.

<!-- block: trend_proj_src_title -->
The District's own forecast, presented at {{meeting}}, {{date}} — watch at {{time}}.

<!-- block: bs_title -->
The audit's debt schedule

<!-- block: bs_lead -->
The audit prints {{total}} of debt service in all, running to {{through}}.

<!-- block: bs_chart_aria -->
{{title}}: each printed period's total debt service, {{first}} to {{last}}. {{values}}. The table below has the principal and interest for every period.

<!-- block: bs_head_period -->
Year ending 30 June

<!-- block: bs_head_principal -->
Principal

<!-- block: bs_head_interest -->
Interest

<!-- block: bs_head_total -->
Total

<!-- block: bs_total_label -->
Total

<!-- block: bs_link_title -->
Open the audit's debt schedule

<!-- block: bs_link_aria -->
{{text}}: open the debt schedule on its page in the audit

<!-- block: bs_note -->
This is the audit's schedule, by year, of the debt service the District owed at 30 June 2025. Debt the District restructured after that date is not reflected in it.

<!-- block: bs_sinking -->
Under this table the audit lists deposits into sinking funds. They are held to repay bonds and are not part of the year-by-year debt service above.

<!-- block: bs_sinking_amount -->
Under this table the audit adds {{sinking}} of deposits into sinking funds. They are held to repay bonds and are not part of the year-by-year debt service above.
