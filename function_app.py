import azure.functions as func
import time
import random
import json

app = func.FunctionApp()

# Configuration: number of virtual sensors and id prefix
SENSOR_COUNT = 20
SENSOR_PREFIX = "sensor"

def generate_random_sensor(readings: int = 10,
                           sensor_count: int = SENSOR_COUNT,
                           sensor_prefix: str = SENSOR_PREFIX,
                           temp_base: float = 20.0,
                           temp_jitter: float = 2.0,
                           wind_base: float = 3.0,
                           wind_jitter: float = 1.5,
                           hum_base: float = 50.0,
                           hum_jitter: float = 5.0,
                           co2_base: float = 420.0,
                           co2_jitter: float = 40.0):
    """Yield JSON strings for random sensor readings.

    Parameters:
    - readings: number of readings to generate
    - *_base / *_jitter: baseline values and +/- jitter ranges

    Each yielded string is a JSON object followed by a newline so it can be
    easily streamed or concatenated.
    """
    for _ in range(readings):
        now_ts = time.time()
        # for each tick yield one reading per sensor id
        for i in range(sensor_count):
            sensor_id = f"{sensor_prefix}-{i+1}"
            temperature = random.uniform(temp_base - temp_jitter, temp_base + temp_jitter)
            wind = random.uniform(max(0.0, wind_base - wind_jitter), wind_base + wind_jitter)
            relative_humidity = random.uniform(max(0.0, hum_base - hum_jitter), min(100.0, hum_base + hum_jitter))
            co2 = random.uniform(max(0.0, co2_base - co2_jitter), co2_base + co2_jitter)

            payload = {
                "ts": now_ts,
                "sensor_id": sensor_id,
                "temperature": round(temperature, 2),
                "wind": round(wind, 2),
                "relative_humidity": round(relative_humidity, 1),
                "co2": int(round(co2))
            }
            yield json.dumps(payload) + "\n"
        # sleep after emitting one tick for all sensors
        time.sleep(1)

def generate_one_reading(sensor_id: str = None,
                         temp_base: float = 20.0,
                         temp_jitter: float = 2.0,
                         wind_base: float = 3.0,
                         wind_jitter: float = 1.5,
                         hum_base: float = 50.0,
                         hum_jitter: float = 5.0,
                         co2_base: float = 420.0,
                         co2_jitter: float = 40.0):
    """Return a single sensor reading as a dict (no sleep).

    If sensor_id is None a random sensor id from the configured range is used.
    """
    if sensor_id is None:
        sid = random.randint(1, SENSOR_COUNT)
        sensor_id = f"{SENSOR_PREFIX}-{sid}"

    now_ts = time.time()
    temperature = random.uniform(temp_base - temp_jitter, temp_base + temp_jitter)
    wind = random.uniform(max(0.0, wind_base - wind_jitter), wind_base + wind_jitter)
    relative_humidity = random.uniform(max(0.0, hum_base - hum_jitter), min(100.0, hum_base + hum_jitter))
    co2 = random.uniform(max(0.0, co2_base - co2_jitter), co2_base + co2_jitter)
    return {
        "ts": now_ts,
        "sensor_id": sensor_id,
        "temperature": round(temperature, 2),
        "wind": round(wind, 2),
        "relative_humidity": round(relative_humidity, 1),
        "co2": int(round(co2)),
    }

@app.route(route="sensor/download")
def main(req: func.HttpRequest) -> func.HttpResponse:
    # Default behavior: return a small batch of sensor readings as JSON lines
    # To change the number of readings use query ?n=5
    n = 10
    try:
        qn = req.params.get('n')
        if qn:
            n = max(1, int(qn))
    except Exception:
        pass

    body = "".join(generate_random_sensor(readings=n))
    return func.HttpResponse(body, status_code=200, mimetype="application/x-ndjson")

@app.route(route="sensor/read")
def sensor_read(req: func.HttpRequest) -> func.HttpResponse:
    """Return a single JSON sensor reading (suitable for polling).

    Query parameters supported:
    - id=<sensor-id> : return one reading for that sensor (e.g. sensor-3)
    - all=1          : return an array with readings for all configured sensors
    If neither is provided a random sensor reading is returned.
    """
    # If an id is provided, return a single sensor reading.
    sid = req.params.get('id')
    if sid:
        reading = generate_one_reading(sensor_id=sid)
        return func.HttpResponse(json.dumps(reading), status_code=200, mimetype="application/json")

    # Otherwise return all sensors as an array (default behavior).
    readings = []
    for i in range(1, SENSOR_COUNT + 1):
        sid = f"{SENSOR_PREFIX}-{i}"
        readings.append(generate_one_reading(sensor_id=sid))
    return func.HttpResponse(json.dumps(readings), status_code=200, mimetype="application/json")


@app.route(route="sensor/ui")
def sensor_ui(req: func.HttpRequest) -> func.HttpResponse:
        """Serve a tiny HTML page that polls `/api/sensor/read` and displays values."""
        html = """
            <!doctype html>
            <html>
            <head>
                <meta charset="utf-8" />
                <title>Sensor Live - All Sensors</title>
                <style>
                    body { font-family: system-ui, sans-serif; padding: 1rem; }
                    table { border-collapse: collapse; width: 100%; }
                    th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }
                    th { background: #f4f4f4; }
                    tr:nth-child(even) { background: #fafafa; }
                    #controls { margin-bottom: 1rem; }
                    .container { display: flex; gap: 20px; align-items: flex-start; }
                    .left { flex: 1; min-width: 0; }
                    .right { width: 260px; }
                    #sensors { width: 100%; }
                    #sensors tbody { max-height: 600px; overflow: auto; display: block; }
                    #sensors thead, #sensors tbody tr { display: table; width: 100%; table-layout: fixed; }
                    #metrics-summary { margin-bottom: 12px; max-width: 720px; }
                    #ranges { width: 100%; }
                    .out-of-range { background: #ffe6e6; color: #900; font-weight: 600; }
                    .in-range { background: #e6ffe6; color: #060; font-weight: 600; }
                </style>
            </head>
            <body>
                <h1>Live Sensors (All)</h1>
                <div id="controls">
                    <label>Polling interval (ms): <input id="interval" value="1000" size="6" /></label>
                    <button id="start">Start</button>
                    <button id="stop" disabled>Stop</button>
                </div>

                <div class="container">
                    <div class="left">
                        <table id="metrics-summary">
                            <thead>
                                <tr><th>Metric</th><th>Unit</th><th>Notes</th></tr>
                            </thead>
                            <tbody>
                                <tr><td>Temperature</td><td>°C</td><td>Ambient temperature</td></tr>
                                <tr><td>Wind</td><td>m/s</td><td>Wind speed</td></tr>
                                <tr><td>Relative Humidity</td><td>%</td><td>Relative humidity</td></tr>
                                <tr><td>CO2</td><td>ppm</td><td>Carbon dioxide level</td></tr>
                            </tbody>
                        </table>

                        <table id="sensors">
                    <thead>
                        <tr>
                            <th>Sensor ID</th>
                            <th>Timestamp</th>
                            <th>Temperature (°C)</th>
                            <th>Wind (m/s)</th>
                            <th>Relative Humidity (%)</th>
                            <th>CO2 (ppm)</th>
                        </tr>
                    </thead>
                    <tbody>
                    </tbody>
                        </table>
                    </div>
                    <div class="right">
                        <h3>Expected ranges</h3>
                        <table id="ranges">
                            <thead>
                                <tr><th>Data</th><th>Range</th></tr>
                            </thead>
                            <tbody>
                                <tr><td>Temperature</td><td>5 .. 18</td></tr>
                                <tr><td>Wind speed</td><td>12 .. 24</td></tr>
                                <tr><td>Relative Humidity</td><td>30 .. 60</td></tr>
                                <tr><td>CO2</td><td>400 .. 1600</td></tr>
                            </tbody>
                        </table>
                    </div>
                </div>

                <script>
                    let timer = null;
                    const startBtn = document.getElementById('start');
                    const stopBtn = document.getElementById('stop');
                    const intervalInput = document.getElementById('interval');
                    const tbody = document.querySelector('#sensors tbody');

                    function renderTable(data){
                        // data is an array of readings for all sensors
                        tbody.innerHTML = '';
                            data.forEach(r => {
                                const tr = document.createElement('tr');
                                const ts = new Date(r.ts * 1000).toLocaleString();
                                // define expected ranges (from spec)
                                const ranges = {
                                    temperature: [5, 18],
                                    wind: [12, 24],
                                    relative_humidity: [30, 60],
                                    co2: [400, 1600]
                                };

                                const tempClass = (r.temperature < ranges.temperature[0] || r.temperature > ranges.temperature[1]) ? 'out-of-range' : 'in-range';
                                const windClass = (r.wind < ranges.wind[0] || r.wind > ranges.wind[1]) ? 'out-of-range' : 'in-range';
                                const humClass = (r.relative_humidity < ranges.relative_humidity[0] || r.relative_humidity > ranges.relative_humidity[1]) ? 'out-of-range' : 'in-range';
                                const co2Class = (r.co2 < ranges.co2[0] || r.co2 > ranges.co2[1]) ? 'out-of-range' : 'in-range';

                                tr.innerHTML = `
                                    <td>${r.sensor_id}</td>
                                    <td>${ts}</td>
                                    <td class="${tempClass}">${r.temperature.toFixed(2)}</td>
                                    <td class="${windClass}">${r.wind.toFixed(2)}</td>
                                    <td class="${humClass}">${r.relative_humidity.toFixed(1)}</td>
                                    <td class="${co2Class}">${r.co2}</td>
                                `;
                                tbody.appendChild(tr);
                            });
                    }

                    async function fetchAll(){
                        try{
                            const res = await fetch('/api/sensor/read');
                            if(!res.ok) throw new Error('HTTP ' + res.status);
                            const j = await res.json();
                            if(Array.isArray(j)){
                                renderTable(j);
                            } else {
                                // if a single object is returned, wrap it
                                renderTable([j]);
                            }
                        }catch(e){
                            tbody.innerHTML = '<tr><td colspan="6">Error: ' + e + '</td></tr>';
                        }
                    }

                    startBtn.addEventListener('click', ()=>{
                        const ms = Math.max(100, parseInt(intervalInput.value||1000));
                        if(timer) clearInterval(timer);
                        fetchAll();
                        timer = setInterval(fetchAll, ms);
                        startBtn.disabled = true;
                        stopBtn.disabled = false;
                    });

                    stopBtn.addEventListener('click', ()=>{
                        if(timer) clearInterval(timer);
                        timer = null;
                        startBtn.disabled = false;
                        stopBtn.disabled = true;
                    });

                    // auto-start
                    startBtn.click();
                </script>
            </body>
            </html>
            """
        return func.HttpResponse(html, status_code=200, mimetype='text/html')


@app.route(route="sensor/stats")
def sensor_stats(req: func.HttpRequest) -> func.HttpResponse:
    """Compute min/max/avg statistics per sensor from simulated data.

    Query parameters:
    - n: number of ticks to simulate (default 10). Each tick emits one reading per sensor.
    - sensor: optional sensor id (e.g. sensor-3) to filter results to a single sensor.

    This function uses the same generator as the simulation pipeline and
    aggregates statistics for temperature, wind, relative_humidity and co2.
    """
    # parse params
    n = 10
    try:
        qn = req.params.get('n')
        if qn:
            n = max(1, int(qn))
    except Exception:
        pass

    sensor_filter = req.params.get('sensor')

    # aggregator structure per sensor and metric
    # stats[sensor_id][metric] = { 'count':int, 'sum':float, 'min':float, 'max':float }
    stats = {}
    total_lines = 0

    for line in generate_random_sensor(readings=n):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        sid = obj.get('sensor_id')
        if sensor_filter and sid != sensor_filter:
            continue

        total_lines += 1
        if sid not in stats:
            stats[sid] = {}

        for metric in ('temperature', 'wind', 'relative_humidity', 'co2'):
            val = obj.get(metric)
            if val is None:
                continue
            m = stats[sid].get(metric)
            if m is None:
                stats[sid][metric] = {'count': 1, 'sum': float(val), 'min': float(val), 'max': float(val)}
            else:
                m['count'] += 1
                m['sum'] += float(val)
                if val < m['min']:
                    m['min'] = float(val)
                if val > m['max']:
                    m['max'] = float(val)

    # compute averages and format result
    result = {'meta': {'ticks': n, 'lines': total_lines}, 'sensors': {}}
    for sid, metrics in stats.items():
        result['sensors'][sid] = {}
        for metric, m in metrics.items():
            avg = m['sum'] / m['count'] if m['count'] else None
            # coerce numeric types nicely: co2 as int, others floats
            if metric == 'co2':
                result['sensors'][sid][metric] = {'min': int(round(m['min'])), 'max': int(round(m['max'])), 'avg': int(round(avg)) if avg is not None else None}
            else:
                result['sensors'][sid][metric] = {'min': round(m['min'], 2), 'max': round(m['max'], 2), 'avg': round(avg, 2) if avg is not None else None}

    return func.HttpResponse(json.dumps(result), status_code=200, mimetype='application/json')