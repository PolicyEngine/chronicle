# Source files for three ACS tables, 2024

Fetched on 25 December 2026 from the Census Bureau's API with a key, bytes unchanged. Leave the key out of any source address. All 11,978 estimates equal those in the Bureau's bulk files of the same tables. Each file is in its package's folder next to this one, such as `acs1_b09021_state_2024`. The generator and the tests read `table_labels.txt` from here.

| File | Request | Bytes | SHA-256 |
|---|---|---:|---|
| acs1_2024_B09021_state.json | https://api.census.gov/data/2024/acs/acs1?get=NAME,group(B09021)&for=state:* | 41925 | 626dc1f41461f8edf3e3a43e537e0e4d4177d4055280d801268776f3ebd2b90c |
| acs1_2024_B09021_us.json | https://api.census.gov/data/2024/acs/acs1?get=NAME,group(B09021)&for=us:1 | 2518 | 8a9ccd932d30410a783f9190704707ee109b2890669217810abee5bf9ba29cbf |
| acs1_2024_B11007_state.json | https://api.census.gov/data/2024/acs/acs1?get=NAME,group(B11007)&for=state:* | 18052 | e8fc38c9616060557d38e19f64a253eee69fea805c5873ad80f4207d06b123f7 |
| acs1_2024_B11007_us.json | https://api.census.gov/data/2024/acs/acs1?get=NAME,group(B11007)&for=us:1 | 1042 | 9579b890432c97ea2aaa6db058b119fe71dc786c4b4c56e20ca67fdc2a44e4ed |
| acs1_2024_B12002_state.json | https://api.census.gov/data/2024/acs/acs1?get=NAME,group(B12002)&for=state:* | 244796 | 14dc8c13bdf9c9d519ec3511465c0c35b610d384750ba9b389365adb1a4f95cf |
| acs1_2024_B12002_us.json | https://api.census.gov/data/2024/acs/acs1?get=NAME,group(B12002)&for=us:1 | 15951 | 1b40f2e96b818827ff032f18c1d11df59ff0fa8e698beb32eeb9cbdda89e7e28 |

`table_labels.txt` holds the lines of these three tables from the Bureau's label file, https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/documentation/ACS20241YR_Table_Shells.txt (7,230,781 bytes, SHA-256 2e4d8a460131be19ca06e87bb478e12ccb4dd44892369245049ee0e463454ad4). It's an extract, not publisher bytes: 32,210 bytes, SHA-256 4aec83ef48b608cd7ab59197e3e15ada04b94c9121dd2e01d973fa11fca8100e.
