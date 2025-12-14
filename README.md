# USGS Groundwater Monitoring Dashboard

An interactive R flexdashboard for analyzing groundwater monitoring data from the USGS National Water Information System (NWIS). This dashboard renders as a **static HTML file** that can be shared, hosted on GitHub Pages, or opened locally in any web browser.

## Quick Start

### Step-by-Step Instructions to Open the Dashboard

#### Step 1: Install R and RStudio

If you don't have R installed:
1. Download R from: https://cran.r-project.org/
2. Download RStudio from: https://posit.co/download/rstudio-desktop/
3. Install both (R first, then RStudio)

#### Step 2: Install Required Packages

Open RStudio and run this command in the Console:

```r
install.packages(c(
  "flexdashboard",
  "crosstalk",
  "dataRetrieval",
  "leaflet",
  "plotly",
  "DT",
  "tidyverse",
  "lubridate",
  "scales",
  "viridis",
  "htmltools",
  "rmarkdown"
))
```

This will take a few minutes. Wait for all packages to install.

#### Step 3: Set Your Working Directory

In RStudio, set the working directory to the folder containing the dashboard files:

**Option A - Using the menu:**
- Click `Session` → `Set Working Directory` → `Choose Directory...`
- Navigate to the `USGS-dashboard` folder and click "Open"

**Option B - Using code:**
```r
setwd("/path/to/USGS-dashboard")  # Replace with your actual path
```

#### Step 4: Fetch USGS Data

Run the data fetching script (this downloads real data from USGS):

```r
source("fetch_data.R")
```

This will:
- Connect to USGS servers
- Download groundwater site information
- Fetch water level measurements
- Fetch water quality data
- Save everything to the `data/` folder

**Note:** This requires an internet connection and may take 2-5 minutes.

#### Step 5: Render the Dashboard

Generate the HTML dashboard:

```r
rmarkdown::render("groundwater_dashboard.Rmd")
```

This creates `groundwater_dashboard.html` in the same folder.

#### Step 6: Open the Dashboard

**Option A - From RStudio:**
- Look in the Files pane (bottom-right)
- Click on `groundwater_dashboard.html`
- Click "View in Web Browser"

**Option B - From File Explorer:**
- Navigate to the USGS-dashboard folder
- Double-click `groundwater_dashboard.html`
- It will open in your default web browser

**Option C - From R:**
```r
browseURL("groundwater_dashboard.html")
```

---

## Dashboard Features

### Page 1: Site Overview
- Interactive Leaflet map with monitoring well locations
- Crosstalk filters for aquifer and well depth (linked to map & table)
- Summary statistics value boxes
- Sortable/searchable data table

### Page 2: Water Level Analysis
- Time series hydrographs with range slider
- Top 10 sites by data coverage
- Seasonal pattern analysis
- Annual trend visualization
- Statistics table

### Page 3: Water Quality
- Chloride, Nitrate, TDS concentration plots
- EPA MCL/SMCL reference lines
- Summary statistics table

### Page 4: Spatial Analysis
- Potentiometric surface visualization
- Cross-section view with well construction
- Well density heat map

---

## Deployment Options

### Option 1: Share as HTML File

The rendered `groundwater_dashboard.html` is self-contained. You can:
- Email it as an attachment
- Share via Dropbox/Google Drive
- Put it on a USB drive

Recipients just double-click to open in any web browser.

### Option 2: GitHub Pages (Free Hosting)

1. Create a GitHub repository

2. Push your files:
```bash
git add .
git commit -m "Add groundwater dashboard"
git push origin main
```

3. Rename the HTML file to `index.html`:
```bash
mv groundwater_dashboard.html index.html
```

4. Enable GitHub Pages:
   - Go to repository Settings → Pages
   - Source: "Deploy from a branch"
   - Branch: `main` / `root`
   - Click Save

5. Your dashboard will be live at:
   `https://yourusername.github.io/repository-name/`

### Option 3: Netlify Drop (Easiest)

1. Go to https://app.netlify.com/drop
2. Drag and drop the entire `USGS-dashboard` folder
3. Get an instant shareable URL

---

## Refreshing Data

To update with the latest USGS data:

```r
# Re-fetch fresh data from USGS
source("fetch_data.R")

# Re-render the dashboard
rmarkdown::render("groundwater_dashboard.Rmd")
```

---

## Project Structure

```
USGS-dashboard/
├── groundwater_dashboard.Rmd    # Main dashboard source
├── groundwater_dashboard.html   # Rendered dashboard (after Step 5)
├── fetch_data.R                 # Data fetching script
├── styles.css                   # Custom CSS styling
├── README.md                    # This file
├── data/                        # Cached USGS data (after Step 4)
│   ├── sites.rds
│   ├── sites.csv
│   ├── water_levels.rds
│   ├── water_levels.csv
│   ├── water_quality.rds
│   ├── water_quality.csv
│   └── summary_stats.rds
└── .gitignore
```

---

## Customization

### Change Study Area

Edit `fetch_data.R` to change the region:

```r
# Example: High Plains (Ogallala) Aquifer in Texas
STATE_CODE <- "TX"
EDWARDS_COUNTIES <- c("Lubbock", "Hale", "Lamb", "Castro", "Parmer")

# Example: All of Massachusetts
STATE_CODE <- "MA"
EDWARDS_COUNTIES <- NULL  # NULL = all counties
```

Then re-run Steps 4-5.

### Available USGS Parameter Codes

| Parameter | Code | Units |
|-----------|------|-------|
| Depth to water | 72019 | ft below land surface |
| Water level elevation | 62610 | ft above NAVD88 |
| Chloride | 00940 | mg/L |
| Nitrate | 00618 | mg/L as N |
| Total dissolved solids | 70300 | mg/L |
| Specific conductance | 00095 | µS/cm |

---

## Troubleshooting

### "Data not found" error
Run `source("fetch_data.R")` first to download data.

### Package installation errors
Try installing packages one at a time:
```r
install.packages("flexdashboard")
install.packages("crosstalk")
# etc.
```

### USGS API timeout
The USGS servers can be slow. Try again later or reduce the number of sites in `fetch_data.R`.

### Dashboard won't render
Check that all packages are installed:
```r
required <- c("flexdashboard", "crosstalk", "leaflet", "plotly", "DT",
              "tidyverse", "lubridate", "scales", "viridis")
missing <- required[!required %in% installed.packages()[,"Package"]]
if(length(missing)) install.packages(missing)
```

---

## Technical Details

### Why Static HTML?

| Shiny Runtime | Static HTML (This Dashboard) |
|---------------|------------------------------|
| Requires server | Works offline |
| Needs shinyapps.io | Any web host or local file |
| Dynamic data loading | Pre-fetched data |
| More features | Faster, simpler, portable |

### Interactivity

Static doesn't mean non-interactive! This dashboard uses:
- **crosstalk** - Links filters across map and table
- **leaflet** - Full pan/zoom/click maps
- **plotly** - Hover, zoom, toggle legends
- **DT** - Sort, search, paginate tables

---

## Data Sources

- [USGS National Water Information System](https://waterdata.usgs.gov/nwis)
- [USGS dataRetrieval Package](https://doi-usgs.github.io/dataRetrieval/)
- [Edwards Aquifer Authority](https://www.edwardsaquifer.org/)

---

## License

MIT License - feel free to use, modify, and share.

---

*Created for educational and portfolio demonstration purposes.*
