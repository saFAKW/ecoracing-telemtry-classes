// Laptop test - no board needed.   g++ -std=c++11 -Wall -Wextra test_main.cpp SensorReading.cpp -o test && ./test
#include "SensorReading.h"
#include <stdio.h>
#include <assert.h>
#include <string.h>

int main() {
    // Temperature conversions
    Temperature t(25.0f);
    assert(t.toFahrenheit() > 76.9f && t.toFahrenheit() < 77.1f);
    assert(t.toKelvin() > 298.1f && t.toKelvin() < 298.2f);

    StatusMonitor mon(60.0f, 55.0f);
    char line[96];

    struct Step { int temp, pot, btn; uint32_t ts; const char* note; };
    Step steps[] = {
        {1000, 2048, 0, 100, "normal"},
        {2600, 3000, 0, 200, "overheat (>=60C)"},
        {2300, 3000, 0, 300, "still overheat (hysteresis)"},
        {1500, 3000, 0, 400, "recovered"},
        {1500, 3000, 1, 500, "e-stop pressed"},
        {1500, 3000, 0, 600, "button released, still latched"},
        {5000, 100,  0, 700, "bad temp raw -> fault"},
    };

    for (size_t i = 0; i < sizeof(steps)/sizeof(steps[0]); ++i) {
        if (i == 6) mon.resetEstop();
        SensorReading r(steps[i].temp, steps[i].pot, steps[i].btn, steps[i].ts);
        mon.apply(r);
        r.toLine(line, sizeof(line));
        printf("%-34s -> %s  (throttle out %.0f%%)\n", steps[i].note, line, r.effectiveThrottlePercent());
    }

    // Matches the agreed base format when checksum is off
    SensorReading r(1000, 2048, 0, 184320);
    StatusMonitor m; m.apply(r);
    r.toLine(line, sizeof(line), false);
    printf("\nno-checksum: %s\n", line);

    // Checksum check
    r.toLine(line, sizeof(line), true);
    char* c = strstr(line, ",CHK:");
    assert(c);
    unsigned got; sscanf(c + 5, "%x", &got);
    assert(got == telemetryChecksum(line, (size_t)(c - line)));
    // CSV row: same number of columns as the header, empty sync cell until the sync wire is seen
    auto countCommas = [](const char* s) { int k = 0; for (; *s; ++s) if (*s == ',') ++k; return k; };
    char csv[192];
    assert(r.toCsv(csv, sizeof(csv), "A", 3) > 0);
    assert(countCommas(csv) == countCommas(SensorReading::csvHeader()));
    assert(strstr(csv, ",OK,0,,,,") != nullptr);   // sync, lat, lon and utc are all empty with no GPS
    printf("csv header : %s\ncsv row    : %s\n", SensorReading::csvHeader(), csv);
    assert(r.toCsv(csv, sizeof(csv), "B", 3, 5000) > 0);
    assert(strstr(csv, ",5000,,,") != nullptr);    // sync filled in, GPS columns still empty
    assert(r.toCsv(csv, 10, "A", 3) == 0);   // too small a buffer gives 0, not an overflow

    // GPS columns: full fix, time only, position only, and extreme coordinates still fit the buffer
    GpsFix fix;
    fix.locationValid = true; fix.latitude = 25.76168; fix.longitude = -80.19179;
    fix.timeValid = true; fix.year = 2026; fix.month = 12; fix.day = 7;
    fix.hour = 18; fix.minute = 48; fix.second = 4;
    assert(r.toCsv(csv, sizeof(csv), "A", 3, 5000, &fix) > 0);
    assert(countCommas(csv) == countCommas(SensorReading::csvHeader()));
    assert(strstr(csv, ",5000,25.761680,-80.191790,2026-12-07T18:48:04Z") != nullptr);
    printf("csv + gps  : %s\n", csv);

    fix.locationValid = false;   // time known, position not
    assert(r.toCsv(csv, sizeof(csv), "A", 3, 0, &fix) > 0);
    assert(strstr(csv, ",,,,2026-12-07T18:48:04Z") != nullptr);
    fix.locationValid = true; fix.timeValid = false;   // position known, time not
    assert(r.toCsv(csv, sizeof(csv), "A", 3, 0, &fix) > 0);
    assert(strstr(csv, ",,25.761680,-80.191790,") != nullptr && csv[strlen(csv) - 1] == ',');
    fix.latitude = -89.999999; fix.longitude = -179.999999;   // longest numbers that can occur
    fix.timeValid = true;
    assert(r.toCsv(csv, sizeof(csv), "A", 3, 4294967295u, &fix) > 0);
    assert(strstr(csv, "-89.999999,-179.999999,") != nullptr);

    printf("All tests passed\n");
    return 0;
}
