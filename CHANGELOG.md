# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
This project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.0.9] 14.12.2026

### Fixed

- Made time conversion more resilient to malformed timepoints
- Fixed error handling


## [0.0.8] 14.12.2026

### Added

- Link to sample template
- Filtering capabilities sample map

## [0.0.7] 08.12.2026

### Added

- Added extract template


## [0.0.6] 06.12.2026

### Added

- Added dereplication template

### Fixed

- Fixed celery beat config (double config overwrote task)

## [0.0.5] 05.12.2026

### Added

- Added redis caching
- Added geonames lookup

### Changed

- Added microorganism template and tutorial links
- Added intention to sample visualization

## [0.0.4] 01.12.2026

### Changed

- Minor fixes to descriptions
- Yanked the microorganism template reference - not ready yet

## [0.0.3] 01.12.2026

### Changed

- Changed reference query instance to query.nanopub.univie.ac.at
- Changed verbosity of frontend, simplified links

## [0.0.2] 27.11.2026

### Added

- Async processing capabilities via Redis and Celery
- Frontend rework
- Nanopub sample map visualization
- Crosslinks to nanopub templates

### Added

## [0.0.1] 20.10.2026

### Added

- Basic FastAPI app serving a debug page
- Docker building
- Automation to push docker image to GHCR.io on release
- Archiving via Zenodo
