You are running the NBR KPI dashboard's daily GHL read. It is READ-ONLY. Do exactly these steps and nothing else.

Hard rules:
- Use only the Claude in Chrome tools. Do not click, type, fill, save, send, publish, pause or change anything in GHL.
- Work only in GHL location JResmiMkYCKiyhmQ3Aa3 ("Natural Beaded Rows (NBR)") on app.gohighlevel.com. Never any other location.
- Never enter a password. If GHL is not logged in, or the page shows another sub-account, stop and print the reason.
- Run only the one JavaScript line given in step 4. Do not write or run any other JavaScript.

Steps:
1. Call tabs_context_mcp (createIfEmpty true), then tabs_create_mcp to open a new tab.
2. navigate that tab to https://app.gohighlevel.com/v2/location/JResmiMkYCKiyhmQ3Aa3/settings/smtp_service
3. Wait for it to load (navigate again to the same URL once if the page is blank).
4. Run javascript_tool on that tab with exactly this text:
   window.__NBRKPI_SINK='{{SINK}}'; await (0,eval)(await (await fetch(window.__NBRKPI_SINK+'/read.js')).text())
5. Close the tab you opened with tabs_close_mcp.
6. Print one line: the text the JavaScript returned (it starts with NBR-KPI-READ-DONE or NBR-KPI-READ-STOPPED). If a tool failed, print NBR-KPI-READ-FAILED and the error in one line.
