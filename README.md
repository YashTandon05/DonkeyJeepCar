# TritonAI_Jeepbot_Current_Directory
Current running directory where all proof of concept, and demo changes were added to these folders and specific clone base code for the boilder plate jeepbot code.

## UC San Diego route planner

The [dashboard guide](docs/dashboard.md) covers the live Point One GPS setup and offline route previews. Try a route from Ridge Walk without connecting the Jeep.

```sh
cd myjeepbot_v6_5/myjeepbot_v6_2
python -m pip install -r requirements_navigation.txt
python -m navigation --demo
```

Open [the dashboard](http://127.0.0.1:8890/). The planner cannot send drive commands. The paths are unverified.
