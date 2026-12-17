The IRS SOI congressional district packages (`soi-congressional-district-2022`
and `soi-congressional-district-2023`) no longer give a fact for the United
States total of the state income tax refunds line (N00700/A00700) or of the
student loan interest deduction (N03210/A03210): four facts go in each tax year
(chronicle#492). Table 1.4 now gives the national total of each line under the
same semantic key (chronicle#449, rule 1). The district file's US cells are 94%
to 99% of Table 1.4's totals. Table 1.4 builds one tax year at a time, so a
bundle built for 2023 has the TY2023 national totals of these lines and not the
TY2022 totals; a build for 2022 has the TY2022 totals and not the TY2023
totals. The district facts and the state totals of the student loan interest
deduction do not change. The 26 United States totals that stay in each package
keep their values and keys; their `layout.record_set_spec_hash` moves, because
their record set lost four measures.
