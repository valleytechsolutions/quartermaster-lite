"""Continuous Wi-Fi and Bluetooth scanning for Quartermaster Lite and Typix.

nl80211.py   the Linux Wi-Fi interface, spoken directly
conductor.py which channels a free radio visits next
fleet.py     the conductor at work on every adapter, as Quartermaster's Wi-Fi fleet
bluetooth.py Bluetooth LE without gaps, and classic Bluetooth on a second controller
helper.py    the small privileged service that starts scans and sets the radio country
client.py    the app's side of that service
country.py   which country to ask for, and when
drive.py     a wardrive that uses all of it
"""
