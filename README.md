# USGS Groundwater Monitoring Dashboard

An interactive R flexdashboard for analyzing groundwater monitoring data from the USGS National Water Information System (NWIS). This dashboard demonstrates hydrogeological data analysis skills for professional portfolio applications.

![Dashboard Preview](preview.png)

## Features

### Page 1: Site Overview
- Interactive Leaflet map showing monitoring well locations
- Popup information (well ID, aquifer, depth, coordinates)
- Summary statistics table
- Filter controls for aquifer unit and well depth range
- Downloadable site data (CSV)

### Page 2: Water Level Analysis
- Time series hydrographs using Plotly
- Multi-well comparison overlay
- Trend analysis with LOESS smoothing
- Seasonal pattern analysis
- Annual trend visualization
- Statistical summary panel

### Page 3: Water Quality
- Parameter selection (chloride, nitrate, TDS, specific conductance, etc.)
- Time series concentration plots
- MCL/guideline reference lines
- Exceedance summary table
- Box plot comparisons
- Piper diagram placeholder (requires major ion data)

### Page 4: Spatial Analysis
- Potentiometric surface visualization
- Cross-section view with well construction
- Flow direction indicators
- Well density distribution
- Spatial statistics summary

## Data Source

Data is retrieved in real-time from the **USGS National Water Information System (NWIS)** using the `dataRetrieval` R package.

**Default Focus Area:** Edwards Aquifer, Texas

The Edwards Aquifer is one of the most productive artesian aquifers in the world, supplying water to over 2 million people in south-central Texas.

## Installation

### Prerequisites

Ensure you have R (≥ 4.0) and RStudio installed on your system.

### Required Packages

```r
# Install required packages
install.packages(c(
  "flexdashboard",
  "shiny",
  "dataRetrieval",
  "leaflet",
  "plotly",
  "dygraphs",
  "DT",
  "tidyverse",
  "sf",
  "lubridate",
  "xts",
  "scales",
  "viridis",
  "htmltools"
))
```

### Running Locally

1. Clone this repository:
```bash
git clone https://github.com/yourusername/USGS-dashboard.git
cd USGS-dashboard
```

2. Open `groundwater_dashboard.Rmd` in RStudio

3. Click "Run Document" or use:
```r
rmarkdown::run("groundwater_dashboard.Rmd")
```

## Deployment

### Option 1: shinyapps.io

1. Install the rsconnect package:
```r
install.packages("rsconnect")
```

2. Set up your shinyapps.io account:
```r
rsconnect::setAccountInfo(
  name = "your-account-name",
  token = "your-token",
  secret = "your-secret"
)
```

3. Deploy:
```r
rsconnect::deployApp(
  appDir = ".",
  appFiles = c("groundwater_dashboard.Rmd", "styles.css"),
  appName = "groundwater-dashboard",
  appTitle = "USGS Groundwater Monitoring Dashboard"
)
```

### Option 2: Posit Connect (RStudio Connect)

```r
rsconnect::deployApp(
  appDir = ".",
  server = "your-connect-server.com",
  account = "your-account"
)
```

### Option 3: Docker Deployment

Create a `Dockerfile`:

```dockerfile
FROM rocker/shiny-verse:latest

RUN R -e "install.packages(c('flexdashboard', 'dataRetrieval', 'leaflet', 'plotly', 'dygraphs', 'DT', 'sf', 'xts', 'scales', 'viridis'))"

COPY . /srv/shiny-server/
COPY styles.css /srv/shiny-server/

EXPOSE 3838

CMD ["/usr/bin/shiny-server"]
```

Build and run:
```bash
docker build -t gw-dashboard .
docker run -p 3838:3838 gw-dashboard
```

## Configuration

### Changing the Study Area

To analyze a different aquifer system, modify the configuration section in the .Rmd file:

```r
# Example: High Plains (Ogallala) Aquifer
STUDY_COUNTIES <- c("Lubbock", "Hale", "Lamb", "Castro", "Parmer")
STATE_CODE <- "TX"

# Example: Massachusetts wells
STUDY_COUNTIES <- NULL  # Use all counties
STATE_CODE <- "MA"
```

### Available USGS Parameter Codes

| Parameter | Code | Units |
|-----------|------|-------|
| Depth to water | 72019 | ft below land surface |
| Water level elevation | 62610 | ft above NAVD88 |
| Chloride | 00940 | mg/L |
| Nitrate | 00618 | mg/L as N |
| Total dissolved solids | 70300 | mg/L |
| Specific conductance | 00095 | µS/cm |
| Sulfate | 00945 | mg/L |
| pH | 00400 | standard units |

## Project Structure

```
USGS-dashboard/
├── groundwater_dashboard.Rmd    # Main dashboard file
├── styles.css                   # Custom CSS styling
├── README.md                    # This file
└── .gitignore                   # Git ignore file
```

## Technical Details

### Methodology

1. **Data Retrieval**: Real-time API calls to USGS NWIS using `dataRetrieval` package
2. **Reactive Framework**: Shiny reactivity for dynamic filtering and updates
3. **Visualization**: Leaflet for maps, Plotly for interactive charts
4. **Analysis**:
   - LOESS smoothing for trend analysis
   - Monthly/annual aggregation for pattern detection
   - IDW interpolation for spatial analysis

### Limitations

- Data availability varies by site and time period
- Large data requests may experience API rate limiting
- Spatial interpolation accuracy depends on well density
- Water quality data can be sparse for some parameters

### Performance Considerations

- Site queries are limited to 50 wells for water levels
- Water quality queries limited to 30 wells
- Use date filters to reduce data volume
- Consider caching for production deployments

## Water Quality Standards

The dashboard references EPA drinking water standards:

| Parameter | MCL/SMCL | Type |
|-----------|----------|------|
| Chloride | 250 mg/L | SMCL |
| Nitrate | 10 mg/L as N | MCL |
| TDS | 500 mg/L | SMCL |
| Sulfate | 250 mg/L | SMCL |

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Acknowledgments

- **USGS** for providing open access to water data through NWIS
- **dataRetrieval** package developers (USGS-R team)
- **Edwards Aquifer Authority** for aquifer information
- **R/Shiny community** for excellent documentation and packages

## Contact

For questions or suggestions, please open an issue on GitHub.

---

*This dashboard was created for educational and portfolio demonstration purposes. Data is retrieved in real-time from USGS servers and may be subject to revision.*
