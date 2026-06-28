# LoRa End Device Registration & Data Retrieval Guide (The Things Network)

This document describes the setup procedure for registering a LoRaWAN end device on **The Things Network (TTN)**, configuring a custom payload formatter for GPS coordinate decoding, and retrieving stored data — including the special cases and limitations encountered during our case study.

---

## 1. Accessing the TTN Console

1. After signing up on The Things Network, click your **username** in the upper-right corner to open the drop-down menu.
2. Select **Console** from the menu.
3. Choose the **region** that matches your device or gateway location (in our case, **Germany**).
4. Under **Existing Clusters** on the left, select **Europe 1** — this is the recommended cluster for our region and is highlighted in blue.

You will now be inside **The Things Stack** interface.

---

## 2. Creating an Application

1. Create a new **application** and assign it any name you like.
2. Once the application is created, proceed to register your end device.

---

## 3. Registering the End Device

There are two ways to register your end device:

### Option A — QR Code (Quickest Method)
Scan the QR code printed on the sticker included with your end device. This automatically populates the required registration fields.

### Option B — Manual Registration (If QR Scanning Fails)
If the QR code doesn't work, register the device manually using one of the following sections:

**B.1 — Select from the LoRaWAN Device Repository**
Search for your device by entering its **brand and model**.

**B.2 — Enter End Device Specifics Manually**
Use this option only if your device cannot be found in the repository. You will need to provide:

| Field | Example Value |
|---|---|
| Frequency Plan | Europe 863–870 MHz (SF9 for RX2 – recommended) |
| LoRaWAN Version | LoRaWAN Specification 1.0.3 |
| Regional Parameters Version | RP001 Regional Parameters 1.0.3, revision A |
| JoinEUI (AppEUI) | Found on the device sticker |
| DeviceEUI | Found on the device sticker |
| End Device ID | Any name of your choice |

Once all fields are filled in and confirmed, click **Register end device**.

---

## 4. Configuring the Uplink Payload Formatter

For our case study, the default uplink format needed to be adjusted so that TTN could correctly decode the GPS coordinates transmitted in our LoRa packets.

**Steps:**
1. Open your application, then go to **Payload formatters** in the left-hand menu.
2. From the drop-down, select **Uplink**.
3. Under **Formatter type**, choose **Custom Javascript Formatter**.
4. Paste in the following decoder script:

```javascript
function decodeUplink(input) {
  var b = input.bytes;
  if (b.length < 9) {
    return { errors: ["Payload too short, expected 9 bytes, got " + b.length] };
  }

  var pkt = b[0];

  // Reassemble signed int32 big-endian for latitude (bytes 1–4)
  var lat = ((b[1] << 24) | (b[2] << 16) | (b[3] << 8) | b[4]);

  // Reassemble signed int32 big-endian for longitude (bytes 5–8)
  var lon = ((b[5] << 24) | (b[6] << 16) | (b[7] << 8) | b[8]);

  // Convert from unsigned to signed 32-bit
  if (lat >= 0x80000000) lat -= 0x100000000;
  if (lon >= 0x80000000) lon -= 0x100000000;

  return {
    data: {
      packet_number: pkt,
      latitude:      lat / 1e6,
      longitude:     lon / 1e6
    }
  };
}
```

This decoder reconstructs the signed 32-bit latitude and longitude values from the raw byte payload and scales them back to standard decimal-degree coordinates.

---

## 5. Generating an API Key

An API key is required for retrieving stored uplink data programmatically.

1. In the left-hand menu of your application, go to **API keys**.
2. Click the blue **+ Add API key** button in the top right.
3. Click **Create API key** at the bottom left.
4. Once generated, **copy the key immediately and save it in an external file** on your PC.

> ⚠️ **Important:** The API key is shown only once and **cannot be retrieved again** after you navigate away. If lost, you will need to generate a new one.

---

## 6. Data Storage & Retrieval — Known Limitations

These are critical constraints to plan around when running experiments on the **free TTN plan**:

- **12-hour storage window:** Stored uplink messages are only retained for **12 hours** on the free plan. Any data retrieval via the API key must happen within this window, or the stored packets will be permanently lost.

- **UI download limit (11 messages):** When using the **Message Storage** section's **Download** option to export a JSON file of stored packets, the interface will export **a maximum of 11 messages**, regardless of how many were actually stored as it only shows the maximum number of messages can be displayed in the user interface of this section in the thing stack.

  This makes the manual download feature **unreliable for anything beyond small-scale tests**. It should only be used when the total number of stored messages does not exceed 11. For larger datasets, retrieval should be done via the **API key** instead, within the 12-hour storage period or you can use the MQTT for real-time retrieval while doing the measurement.

---
