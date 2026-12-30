# Daikin Local

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=daikin_local)

A Home Assistant integration for Daikin, Goodman, and Amana thermostats that expose the Daikin Local API. It talks to the thermostat directly over your local network, with no cloud account.

## Supported devices

Tested with:

- Daikin One+ Thermostat

Should also work with other Daikin, Goodman, and Amana thermostats running firmware that exposes the Local API (`/query/info` and `/control` endpoints).

## Requirements

- A thermostat and Home Assistant on the same network.
- The Local API enabled on the thermostat. On the thermostat, go to Settings > Wi-Fi > Local API and turn it on. The integration cannot connect if this is off.
- The thermostat's IP address, ideally reserved in your router's DHCP settings so it doesn't change.

## Installation

1. Go to Settings > Marketplace.
2. Search for "Daikin Local".
3. Install it and restart Home Assistant.

## Configuration

1. Go to Settings > Devices & services.
2. Select Add integration and search for "Daikin Local".
3. Enter the thermostat's IP address.
4. Leave Port empty unless auto-detection fails. When no port is given, the integration tries port `8081` first and then port `80`. If it still doesn't connect, enter the port manually; `8081` or `80` is typical.

If the thermostat's IP address changes later, use the entry's Reconfigure button to point it at the new address without removing the integration.

### Options

Go to Settings > Devices & services > Daikin Local > Configure to set the poll interval, in seconds. Default 5, range 1 to 600.

## Entities

### Climate

The integration creates a thermostat control. Modes are available as reported by the API (heat, cool, heat/cool, etc). In auto mode the entity uses a target temperature range, and the heat and cool setpoints must be at least the thermostat's setpoint delta apart. Values outside the thermostat's limits are rejected.

### Sensors

- Humidity: current indoor humidity %, only present if the thermostat reports it
- Temperature: current indoor temperature
- State: current equipment state. (Cooling, Heating, Fan, or Idle)

### Configuration entities

- Fan circulate: sets the thermostat's air circulation mode (Off, On, or Scheduled)
- Setpoint delta: minimum gap between the heat and cool setpoints

The thermostat's setpoint limits and setpoint delta are read from the device and applied to target temperature changes.
