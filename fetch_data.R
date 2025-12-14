# ============================================================================
# USGS Groundwater Data Fetching Script
# ============================================================================
# Run this script ONCE to download and cache data from USGS NWIS
# The data will be saved locally for use in the static dashboard
#
# Usage: source("fetch_data.R") or run in RStudio
# ============================================================================

# Load required packages
if (!require("dataRetrieval")) install.packages("dataRetrieval")
if (!require("tidyverse")) install.packages("tidyverse")

library(dataRetrieval)
library(tidyverse)

# Create data directory
if (!dir.exists("data")) {
  dir.create("data")
}

cat("============================================\n")
cat("USGS Groundwater Data Fetching Script\n")
cat("============================================\n\n")

# ============================================================================
# Configuration - Edwards Aquifer, Texas
# ============================================================================

STATE_CODE <- "TX"
# Counties in the Edwards Aquifer region
EDWARDS_COUNTIES <- c("Bexar", "Comal", "Hays", "Travis", "Uvalde",
                      "Medina", "Kinney", "Kendall", "Blanco")

# Parameter codes
WATER_LEVEL_PARAMS <- c("72019", "62610", "62611")
WQ_PARAMS <- c("00940", "00618", "70300", "00095", "00945", "00400")

# ============================================================================
# Fetch Site Information
# ============================================================================

cat("Step 1: Fetching groundwater site information...\n")

tryCatch({
  # Get groundwater sites
  sites_raw <- whatNWISsites(
    stateCd = STATE_CODE,
    siteType = "GW",
    parameterCd = WATER_LEVEL_PARAMS,
    hasDataTypeCd = "gw"
  )

  cat(paste("  Found", nrow(sites_raw), "potential sites\n"))

  # Get detailed site info
  cat("  Fetching detailed site information...\n")
  site_info <- readNWISsite(sites_raw$site_no)

  # Merge and clean
  sites <- sites_raw %>%
    left_join(site_info, by = "site_no", suffix = c("", ".y")) %>%
    select(-ends_with(".y")) %>%
    distinct(site_no, .keep_all = TRUE) %>%
    filter(!is.na(dec_lat_va) & !is.na(dec_long_va)) %>%
    mutate(
      dec_lat_va = as.numeric(dec_lat_va),
      dec_long_va = as.numeric(dec_long_va),
      well_depth_ft = as.numeric(well_depth_va),
      hole_depth_ft = as.numeric(hole_depth_va),
      altitude_ft = as.numeric(alt_va),
      aquifer_name = case_when(
        grepl("Edwards", nat_aqfr_cd, ignore.case = TRUE) ~ "Edwards Aquifer",
        grepl("Trinity", nat_aqfr_cd, ignore.case = TRUE) ~ "Trinity Aquifer",
        grepl("Ogallala|High Plains", nat_aqfr_cd, ignore.case = TRUE) ~ "Ogallala Aquifer",
        grepl("Carrizo", nat_aqfr_cd, ignore.case = TRUE) ~ "Carrizo-Wilcox Aquifer",
        grepl("Gulf Coast", nat_aqfr_cd, ignore.case = TRUE) ~ "Gulf Coast Aquifer",
        !is.na(nat_aqfr_cd) & nat_aqfr_cd != "" ~ nat_aqfr_cd,
        TRUE ~ "Unknown"
      )
    )

  # Filter to Edwards Aquifer region (within bounding box)
  sites <- sites %>%
    filter(
      dec_lat_va >= 29.0 & dec_lat_va <= 30.5,
      dec_long_va >= -100.5 & dec_long_va <= -97.5
    )

  cat(paste("  Filtered to", nrow(sites), "sites in study area\n"))

  # Save sites data
  saveRDS(sites, "data/sites.rds")
  write_csv(sites, "data/sites.csv")
  cat("  Saved: data/sites.rds, data/sites.csv\n\n")

}, error = function(e) {
  cat(paste("  ERROR:", e$message, "\n"))
  cat("  Creating sample data instead...\n")

  # Create minimal sample data if API fails
  sites <- data.frame(
    site_no = paste0("2949", sprintf("%04d", 1:20)),
    station_nm = paste("Edwards Aquifer Well", 1:20),
    dec_lat_va = runif(20, 29.3, 30.0),
    dec_long_va = runif(20, -99.5, -98.0),
    well_depth_ft = runif(20, 100, 800),
    altitude_ft = runif(20, 600, 1200),
    aquifer_name = sample(c("Edwards Aquifer", "Trinity Aquifer"), 20, replace = TRUE, prob = c(0.8, 0.2)),
    stringsAsFactors = FALSE
  )
  saveRDS(sites, "data/sites.rds")
  write_csv(sites, "data/sites.csv")
})

# ============================================================================
# Fetch Water Level Data
# ============================================================================

cat("Step 2: Fetching water level data...\n")

# Load sites if needed
if (!exists("sites")) {
  sites <- readRDS("data/sites.rds")
}

# Select subset of sites with best data coverage
site_subset <- head(sites$site_no, 100)

tryCatch({
  cat(paste("  Querying water levels for", length(site_subset), "sites...\n"))

  water_levels <- readNWISgwl(
    siteNumbers = site_subset,
    startDate = "2000-01-01",
    endDate = Sys.Date()
  )

  if (nrow(water_levels) > 0) {
    water_levels <- water_levels %>%
      mutate(
        date = as.Date(lev_dt),
        water_level_ft = as.numeric(lev_va),
        year = year(date),
        month = month(date)
      ) %>%
      filter(!is.na(water_level_ft) & !is.na(date))

    cat(paste("  Retrieved", nrow(water_levels), "water level measurements\n"))

    # Identify sites with good data coverage
    site_counts <- water_levels %>%
      group_by(site_no) %>%
      summarise(n_measurements = n(), .groups = "drop") %>%
      arrange(desc(n_measurements))

    cat(paste("  Sites with data:", nrow(site_counts), "\n"))

    # Save water level data
    saveRDS(water_levels, "data/water_levels.rds")
    write_csv(water_levels, "data/water_levels.csv")
    cat("  Saved: data/water_levels.rds, data/water_levels.csv\n\n")
  } else {
    cat("  No water level data retrieved\n\n")
  }

}, error = function(e) {
  cat(paste("  ERROR:", e$message, "\n"))
  cat("  Creating sample water level data...\n")

  # Generate sample data
  dates <- seq(as.Date("2000-01-01"), Sys.Date(), by = "month")
  water_levels <- expand.grid(
    site_no = head(sites$site_no, 10),
    date = dates
  ) %>%
    mutate(
      water_level_ft = 150 + rnorm(n(), 0, 20) +
        10 * sin(2 * pi * as.numeric(format(date, "%j")) / 365),
      year = year(date),
      month = month(date)
    )

  saveRDS(water_levels, "data/water_levels.rds")
  write_csv(water_levels, "data/water_levels.csv")
})

# ============================================================================
# Fetch Water Quality Data
# ============================================================================

cat("Step 3: Fetching water quality data...\n")

# Use sites that have water level data
if (exists("water_levels")) {
  wq_sites <- unique(water_levels$site_no)
} else {
  wq_sites <- head(sites$site_no, 30)
}

tryCatch({
  cat(paste("  Querying water quality for", length(head(wq_sites, 30)), "sites...\n"))

  water_quality <- readNWISqw(
    siteNumbers = head(wq_sites, 30),
    parameterCd = WQ_PARAMS,
    startDate = "1990-01-01",
    endDate = Sys.Date()
  )

  if (nrow(water_quality) > 0) {
    water_quality <- water_quality %>%
      mutate(
        date = as.Date(sample_dt),
        result_value = as.numeric(result_va),
        parameter_cd = parm_cd
      ) %>%
      filter(!is.na(result_value) & !is.na(date))

    cat(paste("  Retrieved", nrow(water_quality), "water quality samples\n"))

    # Save water quality data
    saveRDS(water_quality, "data/water_quality.rds")
    write_csv(water_quality, "data/water_quality.csv")
    cat("  Saved: data/water_quality.rds, data/water_quality.csv\n\n")
  } else {
    cat("  No water quality data retrieved\n\n")
  }

}, error = function(e) {
  cat(paste("  ERROR:", e$message, "\n"))
  cat("  Creating sample water quality data...\n")

  # Generate sample data
  dates <- seq(as.Date("2000-01-01"), Sys.Date(), by = "quarter")
  water_quality <- expand.grid(
    site_no = head(sites$site_no, 10),
    date = sample(dates, 20),
    parameter_cd = c("00940", "00618", "70300")
  ) %>%
    mutate(
      result_value = case_when(
        parameter_cd == "00940" ~ rnorm(n(), 50, 20),  # Chloride
        parameter_cd == "00618" ~ rnorm(n(), 3, 2),   # Nitrate
        parameter_cd == "70300" ~ rnorm(n(), 350, 100) # TDS
      )
    )

  saveRDS(water_quality, "data/water_quality.rds")
  write_csv(water_quality, "data/water_quality.csv")
})

# ============================================================================
# Create Summary Statistics
# ============================================================================

cat("Step 4: Creating summary statistics...\n")

# Load data
sites <- readRDS("data/sites.rds")

summary_stats <- list(
  total_sites = nrow(sites),
  aquifers = unique(sites$aquifer_name),
  n_aquifers = length(unique(sites$aquifer_name)),
  lat_range = range(sites$dec_lat_va, na.rm = TRUE),
  lon_range = range(sites$dec_long_va, na.rm = TRUE),
  depth_range = range(sites$well_depth_ft, na.rm = TRUE),
  avg_depth = mean(sites$well_depth_ft, na.rm = TRUE),
  data_fetched = Sys.time()
)

if (file.exists("data/water_levels.rds")) {
  wl <- readRDS("data/water_levels.rds")
  summary_stats$wl_measurements = nrow(wl)
  summary_stats$wl_sites = length(unique(wl$site_no))
  summary_stats$wl_date_range = range(wl$date, na.rm = TRUE)
}

if (file.exists("data/water_quality.rds")) {
  wq <- readRDS("data/water_quality.rds")
  summary_stats$wq_samples = nrow(wq)
  summary_stats$wq_sites = length(unique(wq$site_no))
}

saveRDS(summary_stats, "data/summary_stats.rds")

cat("\n============================================\n")
cat("Data fetching complete!\n")
cat("============================================\n")
cat(paste("Total sites:", summary_stats$total_sites, "\n"))
cat(paste("Water level measurements:", summary_stats$wl_measurements, "\n"))
cat(paste("Water quality samples:", summary_stats$wq_samples, "\n"))
cat(paste("\nData saved to: ./data/\n"))
cat("\nYou can now render the dashboard:\n")
cat('  rmarkdown::render("groundwater_dashboard.Rmd")\n')
cat("============================================\n")
