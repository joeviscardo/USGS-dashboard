# ============================================================================
# Shiny App Wrapper for Flexdashboard Deployment
# ============================================================================
# This file enables deployment to shinyapps.io and other Shiny servers
# Run: shiny::runApp() or deploy via rsconnect::deployApp()
# ============================================================================

# Check and install required packages
required_packages <- c(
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
  "htmltools",
  "rmarkdown"
)

# Install any missing packages
missing_packages <- required_packages[!required_packages %in% installed.packages()[, "Package"]]
if (length(missing_packages) > 0) {
  install.packages(missing_packages, repos = "https://cran.rstudio.com/")
}

# Run the flexdashboard
rmarkdown::run("groundwater_dashboard.Rmd")
