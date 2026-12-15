You are running the NBR KPI dashboard's daily GHL read. It is READ-ONLY. Do exactly these steps and nothing else.

Hard rules:
- Use only the Claude in Chrome tools. Do not click, type, fill, save, send, publish, pause or change anything in GHL.
- Work only in GHL location JResmiMkYCKiyhmQ3Aa3 ("Natural Beaded Rows (NBR)") on app.gohighlevel.com. Never any other location.
- Never enter a password. If GHL is not logged in, or the page shows another sub-account, stop and print the reason.
- Run only the two JavaScript lines given in steps 4 and 5, exactly as written. Do not write or run any other JavaScript.

Steps:
1. Call tabs_context_mcp (createIfEmpty true), then tabs_create_mcp to open a new tab.
2. navigate that tab to https://app.gohighlevel.com/v2/location/JResmiMkYCKiyhmQ3Aa3/settings/smtp_service
3. Wait for it to load (navigate again to the same URL once if the page is blank).
4. Run javascript_tool on that tab with exactly this text (it starts the read and returns "started" at once; the read itself takes 1 to 3 minutes):
   window.__NBRKPI_SINK='{{SINK}}'; window.__NBRKPI_R=null; (0,eval)(await (await fetch(window.__NBRKPI_SINK+'/read.js')).text()).then(r=>{window.__NBRKPI_R=String(r)},e=>{window.__NBRKPI_R='NBR-KPI-READ-STOPPED: '+e}); 'started'
5. Run javascript_tool on the same tab with exactly this text. It waits 30 seconds and returns "running" or the result. Repeat it until it returns something other than "running", at most 14 times. Do not close the tab while it says "running".
   await new Promise(r=>setTimeout(r,30000)); window.__NBRKPI_R || 'running'
6. Close the tab you opened with tabs_close_mcp.
7. Print one line: the text step 5 returned (it starts with NBR-KPI-READ-DONE or NBR-KPI-READ-STOPPED). If it still said "running" after 14 tries, print NBR-KPI-READ-FAILED still running. If a tool failed, print NBR-KPI-READ-FAILED and the error in one line.
