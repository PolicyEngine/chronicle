Read six more lines from IRS SOI Publication 1304 Table 1.4
(`soi-table-1-4`), returns and amount at the all-returns total and its 19 AGI
classes, for tax years 2020 to 2023 (chronicle#492): state income tax refunds
(Schedule 1 line 1); sales of property other than capital assets from Form 4797
(Schedule 1 line 4), as a net gain and a net loss; total Social Security
benefits (Form 1040 line 6a), which Table 1.4 footnotes as not included in
total income; and the educator expenses, health savings account and student
loan interest deductions, each the amount allowed on the return. That is 280
facts a year: the package now has 63 measures, and 1,260 facts a year for
TY2021 to TY2023 (1,100 for TY2020). The refunds and student loan interest
measures carry the ids, concepts and labels of the congressional district
packages (`taxable_state_local_income_tax_refunds_*`, N00700/A00700;
`student_loan_interest_deduction_*`, N03210/A03210). The other measures are
`other_property_sales_net_gain_*`, `other_property_sales_net_loss_*`,
`total_social_security_*`, `educator_expense_ald*` and
`health_savings_account_ald*`. The columns move between the TY2021 and TY2022
files, and from the Social Security total on also between the TY2020 and
TY2021 files; each measure guards the column number that row 8 prints above
it. The package's existing facts keep their values, keys and cells. Only
`layout.record_set_spec_hash` moves, for every year.
