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
    """Serve a dark 'hacker terminal' UI that polls `/api/sensor/read` and highlights ranges."""
    html = """
    <!doctype html>
    <html>
    <head>
      <meta charset="utf-8" />
      <meta name="viewport" content="width=device-width,initial-scale=1" />
      <title>Live Sensors — Terminal</title>
      <style>
        :root{--bg:#01040a;--panel:#051226;--muted:#89b7d6;--accent:#3bd1ff;--good:#36ff99;--bad:#ff5c7a}
        html,body{height:100%}
        body{margin:0;background:linear-gradient(180deg,var(--bg),#021025 160%);color:var(--muted);font-family:Consolas,monaco,monospace;padding:18px}
        h1{margin:0 0 12px;color:var(--accent)}
        .controls{margin-bottom:12px}
                input,button{background:transparent;border:1px solid rgba(59,209,255,0.12);color:var(--muted);padding:6px 8px;border-radius:6px}
                button{cursor:pointer;border-color:rgba(59,209,255,0.18);transition:all 150ms ease}
                /* disabled visual state: show a dimmed / tinted appearance and not-allowed cursor */
                button:disabled{
                    opacity:0.5;
                    color: rgba(59,209,255,0.35);
                    border-color: rgba(59,209,255,0.06);
                    background: rgba(59,209,255,0.02);
                    cursor: not-allowed;
                    box-shadow: none;
                }
                /* enabled primary accent for clickable buttons */
                button:enabled{ color: var(--accent) }
        .container{display:flex;gap:18px;align-items:flex-start}
        .left{flex:1;min-width:0}
        .panel{background:linear-gradient(180deg,var(--panel),rgba(6,14,28,0.85));padding:12px;border-radius:8px;border:1px solid rgba(255,255,255,0.02)}
        table{width:100%;border-collapse:collapse}
        thead th{color:var(--accent);text-align:left;padding:8px}
        td{padding:10px;border-bottom:1px dashed rgba(255,255,255,0.03)}
        .in-range{color:var(--good);font-weight:700}
        .out-of-range{color:var(--bad);font-weight:700}
        @media(max-width:900px){.container{flex-direction:column}}
      </style>
    </head>
    <body>
            <h1>Live Sensors (All)</h1>
            <div class="controls">
                <label>Polling ms: <input id="interval" value="1000" size="6"></label>
                <button id="start">Start</button>
                <button id="stop" disabled>Stop</button>
                <span id="ranges-inline" style="margin-left:12px;color:rgba(255,255,255,0.5);font-size:0.95em">Ranges: Temp 5–18°C | Wind 12–24 m/s | RH 30–60% | CO2 400–1600 ppm</span>
            </div>
      <div class="container">
        <div class="left panel">
          <table id="sensors"><thead><tr><th>Sensor</th><th>Time</th><th>Temp</th><th>Wind</th><th>RH</th><th>CO2</th></tr></thead><tbody></tbody></table>
        </div>
      </div>
      <script>
        let timer=null;const tbody=document.querySelector('#sensors tbody');
    function render(data){tbody.innerHTML='';data.forEach(r=>{const tr=document.createElement('tr');const d=new Date(r.ts*1000);const ts=d.toLocaleString()+'.'+String(d.getMilliseconds()).padStart(3,'0');const ranges={temperature:[5,18],wind:[12,24],relative_humidity:[30,60],co2:[400,1600]};const tcls=(r.temperature<ranges.temperature[0]||r.temperature>ranges.temperature[1])?'out-of-range':'in-range';const wcls=(r.wind<ranges.wind[0]||r.wind>ranges.wind[1])?'out-of-range':'in-range';const hcls=(r.relative_humidity<ranges.relative_humidity[0]||r.relative_humidity>ranges.relative_humidity[1])?'out-of-range':'in-range';const ccls=(r.co2<ranges.co2[0]||r.co2>ranges.co2[1])?'out-of-range':'in-range';tr.innerHTML=`<td>${r.sensor_id}</td><td>${ts}</td><td class="${tcls}">${r.temperature.toFixed(2)}</td><td class="${wcls}">${r.wind.toFixed(2)}</td><td class="${hcls}">${r.relative_humidity.toFixed(1)}</td><td class="${ccls}">${r.co2}</td>`;tbody.appendChild(tr)})}
        async function fetchAll(){try{const res=await fetch('/api/sensor/read');if(!res.ok)throw new Error(res.status);const j=await res.json();render(Array.isArray(j)?j:[j])}catch(e){tbody.innerHTML='<tr><td colspan="6">Error: '+e+'</td></tr>'}}
        document.getElementById('start').addEventListener('click',()=>{const ms=Math.max(100,parseInt(document.getElementById('interval').value||1000));if(timer)clearInterval(timer);fetchAll();timer=setInterval(fetchAll,ms);document.getElementById('start').disabled=true;document.getElementById('stop').disabled=false});
        document.getElementById('stop').addEventListener('click',()=>{if(timer)clearInterval(timer);timer=null;document.getElementById('start').disabled=false;document.getElementById('stop').disabled=true});
        document.getElementById('start').click();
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