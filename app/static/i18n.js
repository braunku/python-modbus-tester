/* UI translations. Keys are the English text; {name} placeholders are filled by t(key, {name: value}).
   Server-side texts (test messages, module descriptions, blink-code texts, PDFs) stay in English.
   Check coverage with: python tools/i18n_keys.py */
"use strict";
const I18N_LANGS = { en: "English", zh: "中文", de: "Deutsch", es: "Español" };
const I18N_LOCALES = { en: "en-US", zh: "zh-CN", de: "de-DE", es: "es-ES" };

const I18N_DICT = /*DICT*/{
  "en": {
    "sim.help": "Used by the addresses <b>simulate</b> … <b>simulate6</b> (Node I/O page and fleet). Fault scenarios still apply where they fit the layout: <b>simulate2</b> slow fan 3, <b>simulate3</b> fan 2 silent, <b>simulate4</b> open RTD at module 5 ch 1 + broken 4–20 mA wire at module 6 ch 2 + leak (DI module 1 ch 1), <b>simulate5</b> modules 4 and 6 swapped, <b>simulate6</b> K-bus blink code 4–6. Simulated fans follow the AO channels assigned to them in the profile."
  },
  "zh": {
    "Digital input, {n} ch": "数字量输入，{n} 通道", "Digital output, {n} ch": "数字量输出，{n} 通道", "Digital I/O, {n} bit": "数字量 I/O，{n} 位",
    "Node Tester": "节点测试仪", "Node I/O": "节点 I/O", "Fleet": "节点群", "Test runs": "测试运行", "Profile": "配置文件",
    "Simulator": "模拟器", "Setup": "设置", "Language": "语言", "Toggle dark mode": "切换深色模式",
    "IP address, host:port, or simulate": "IP 地址、主机:端口 或 simulate", "Scan K-bus": "扫描 K-bus", "Live I/O": "实时 I/O",
    "All outputs off": "关闭所有输出", "Simulated healthy node": "模拟节点：正常", "Simulated node: slow fan": "模拟节点：风扇转速过低",
    "Simulated node: fan not responding": "模拟节点：风扇无响应", "Simulated node: open PT100 + leak": "模拟节点：PT100 开路 + 泄漏",
    "Simulated node: swapped modules": "模拟节点：模块位置互换", "Simulated node: K-bus fault (I/O LED blink code 4-6)": "模拟节点：K-bus 故障（I/O LED 闪码 4-6）",
    "Digital input": "数字量输入", "Digital output": "数字量输出", "Analog input": "模拟量输入", "Analog output": "模拟量输出", "Specialty": "特殊模块",
    "Size": "大小", "Add node": "添加节点", "Name (e.g. Node 01)": "名称（例如 Node 01）", "Location / rack": "位置 / 机柜", "Add": "添加",
    "Add a range": "批量添加", "Name prefix": "名称前缀", "First IP": "起始 IP", "Count": "数量", "Port (502)": "端口 (502)", "Add range": "添加范围",
    "Import CSV": "导入 CSV", "name, address, location, notes": "名称, 地址, 位置, 备注", "Import": "导入", "Check all nodes": "检查所有节点",
    "Re-check every node every 5 seconds while this page is open": "此页面打开时每 5 秒重新检查所有节点", "Recheck every 5 s": "每 5 秒重新检查",
    "Adds simulate1..simulate5 (healthy + 4 fault scenarios)": "添加 simulate1..simulate5（正常 + 4 种故障场景）", "Add 5 simulated nodes": "添加 5 个模拟节点",
    "Test selected nodes…": "测试所选节点…", "Name": "名称", "Address": "地址", "Location": "位置", "Status": "状态", "Modules": "模块", "Layout": "布局",
    "Run history": "运行历史", "Started": "开始时间", "Operator": "操作员", "Nodes": "节点", "Passed": "通过", "Failed": "失败", "Failures": "失败项",
    "Warnings": "警告", "Save profile": "保存配置文件", "Reload": "重新加载", "Load factory default": "加载出厂默认", "Known-good node IP": "正常节点的 IP",
    "Learn layout from node": "从节点学习布局", "Simulated node modules": "模拟节点模块", "Copy profile's expected layout": "复制配置文件中的预期布局",
    "Copy from a node…": "从节点复制…", "Factory default": "出厂默认", "Save & restart simulated nodes": "保存并重启模拟节点",
    "sim.help": "用于地址 <b>simulate</b> … <b>simulate6</b>（节点 I/O 页面和节点群）。故障场景在布局匹配时仍然生效：<b>simulate2</b> 风扇 3 转速过低，<b>simulate3</b> 风扇 2 无响应，<b>simulate4</b> 模块 5 通道 1 RTD 开路 + 模块 6 通道 2 的 4–20 mA 断线 + 泄漏（DI 模块 1 通道 1），<b>simulate5</b> 模块 4 和 6 互换，<b>simulate6</b> K-bus 闪码 4–6。模拟风扇跟随配置文件中为其分配的 AO 通道。",
    "Preview": "预览", "Module": "模块", "Type": "类型", "Process image": "过程映像", "Add module": "添加模块", "Site & branding": "站点与品牌",
    "Site / project name": "站点 / 项目名称", "e.g. Data Center 3 – Cooling": "例如 数据中心 3 – 冷却", "Logo (top right, reports)": "徽标（右上角、报告）",
    "Remove logo": "删除徽标", "PNG or JPG appear in the PDF reports too; SVG/WebP only in the web pages. Max 2 MB.": "PNG 或 JPG 也会显示在 PDF 报告中；SVG/WebP 仅显示在网页中。最大 2 MB。",
    "Theme": "主题", "Light": "浅色", "Dark": "深色", "(saved in this browser)": "（保存在此浏览器中）",
    "Use the language menu at the top right (saved in this browser).": "使用右上角的语言菜单（保存在此浏览器中）。",
    "Part numbers shown for digital modules": "数字量模块显示的型号",
    "Digital modules only report their channel count and direction, not their article number. Choose which part number the node graphic shows for each kind.": "数字量模块只报告通道数和方向，不报告订货号。请选择节点图形中每种模块显示的型号。",
    "Save setup": "保存设置", "Start test sequence": "开始测试序列",
    "⚠ Every digital output will be switched, analog outputs driven and fans started on the selected nodes. Make sure the equipment is safe to operate.": "⚠ 所选节点上的每个数字量输出都将被切换，模拟量输出将被驱动，风扇将启动。请确保设备可以安全运行。",
    "Notes": "备注", "Cancel": "取消", "Start test": "开始测试",
    "750-362 Modbus TCP fieldbus coupler": "750-362 Modbus TCP 现场总线耦合器", "750-602 potential feed (passive, always right of the coupler)": "750-602 电源馈入模块（无源，始终位于耦合器右侧）",
    "750-600 end module": "750-600 终端模块", "not readable": "无法读取", "OK · I/O LED green": "正常 · I/O LED 绿色", "I/O LED blink code {code}": "I/O LED 闪码 {code}",
    "What to do:": "处理方法：", "I/O LED: fast red flashing, then {code} red flash(es), then {arg} red flash(es), repeated.": "I/O LED：快速红色闪烁，然后红色闪烁 {code} 次，再红色闪烁 {arg} 次，循环重复。",
    "I/O LED: fast red flashing, then {code} red flash(es), repeated.": "I/O LED：快速红色闪烁，然后红色闪烁 {code} 次，循环重复。",
    "Read from registers 0x1020 / 0x1021.": "读取自寄存器 0x1020 / 0x1021。", "Switch all digital outputs off and set all analog outputs to 0?": "关闭所有数字量输出并将所有模拟量输出设为 0？",
    "Enter the node IP address": "请输入节点 IP 地址", "Scanning…": "扫描中…", "Scanned {time}": "已扫描 {time}", "Scan failed:": "扫描失败：",
    "no expected layout": "无预期布局", "matches profile": "与配置文件一致", "differs from profile": "与配置文件不一致", "Coupler": "耦合器",
    "SIMULATED": "模拟", "Firmware": "固件", "Analog in / out": "模拟量 入 / 出", "words": "字", "Digital in / out": "数字量 入 / 出", "bits": "位",
    "Watchdog": "看门狗", "off": "关闭", "Coupler status": "耦合器状态", "OFF": "关", "Ch": "通道", "Raw": "原始值", "Value": "数值", "Sensor": "传感器",
    "Broken-wire / short-circuit detection:": "断线 / 短路检测：", "RTD (850 °C / −200 °C limit)": "RTD（850 °C / −200 °C 极限）", "RTD (150 °C / −30 °C limit)": "RTD（150 °C / −30 °C 极限）", "4–20 mA status bits": "4–20 mA 状态位",
    "Output (raw)": "输出（原始值）", "Force": "强制", "Set": "设置", "Fan monitor": "风扇监视", "Slave": "从站", "Read": "读取", "auto": "自动",
    "Raw RTU console": "原始 RTU 控制台", "Function": "功能码", "Read holding": "读保持寄存器", "Read input": "读输入寄存器", "Write single": "写单个寄存器",
    "Write multiple": "写多个寄存器", "Register": "寄存器", "Count / value(s)": "数量 / 数值", "Count for reads; value or comma separated values for writes": "读取时为数量；写入时为数值或以逗号分隔的数值",
    "Send RTU request": "发送 RTU 请求", "Init module": "初始化模块", "Swap PI byte order": "交换 PI 字节顺序", "Point": "点位", "Module initialized": "模块已初始化",
    "ON": "开", "OK": "正常", "Live": "实时", "online": "在线", "offline": "离线", "no profile": "无配置", "mismatch": "不匹配", "Open I/O": "打开 I/O",
    "Edit": "编辑", "No nodes yet. Add them above.": "暂无节点。请在上方添加。", "Remove {name} ({address})?": "删除 {name}（{address}）？",
    "{n} node(s)": "{n} 个节点", "{n} node(s) added": "已添加 {n} 个节点", "{n} node(s) imported": "已导入 {n} 个节点", "Checking all nodes…": "正在检查所有节点…",
    "{on}/{total} online · checked {time}": "{on}/{total} 在线 · 检查于 {time}", "Select the nodes to test": "请选择要测试的节点", "{n} node(s):": "{n} 个节点：",
    "Open": "打开", "No test runs yet. Start one from the Fleet tab.": "暂无测试运行。请在“节点群”页开始测试。", "Node": "节点", "State": "状态",
    "Current step": "当前步骤", "Pass": "通过", "Fail": "失败", "Warn": "警告", "Step": "步骤", "Item": "项目", "Expected": "预期", "Actual": "实际",
    "Problem": "问题", "No problems so far.": "目前没有问题。", "No problems found.": "未发现问题。", "Run": "运行", "Cancel run": "取消运行",
    "PDF punch list": "PDF 问题清单", "PDF full results": "PDF 完整结果", "Printable punch list": "可打印问题清单", "Punch list CSV": "问题清单 CSV",
    "All results CSV": "全部结果 CSV", "Full report": "完整报告", "Nodes with faults": "有故障的节点", "Broken wire / short circuit on assigned analog inputs": "已分配模拟量输入的断线 / 短路",
    "Sensor faults": "传感器故障", "Profile test cases": "配置文件中的测试用例", "burn-in · {n} cycles": "老化测试 · {n} 个周期", "Test cases passed": "测试用例通过",
    "Punch list": "问题清单", "Cancel this run? Nodes will be put in safe state.": "取消此运行？节点将被置于安全状态。", "Test cases": "测试用例",
    "{ok}/{n} passed": "{ok}/{n} 通过", "Case": "用例", "Cycle": "周期", "Result": "结果", "Pass rate": "通过率", "PASS": "通过", "FAIL": "失败",
    "cycle": "周期", "hold": "保持", "settle": "稳定", "Pass criteria": "通过条件", "Measured": "测量值", "no expectations": "无判定条件", "Fingerprint": "信号指纹",
    "hover for values · dashed = pass limit": "悬停查看数值 · 虚线 = 判定限值", "No samples recorded.": "未记录采样数据。",
    "Replace the editor contents with the factory default profile? (Not saved until you click Save.)": "用出厂默认配置替换编辑器内容？（点击“保存”后才会保存。）",
    "Saved {time}": "已保存 {time}", "Profile saved": "配置文件已保存", "Enter the IP of a known-good node": "请输入正常节点的 IP",
    "Overwrite expected_layout with the modules found on {address}?": "用 {address} 上找到的模块覆盖 expected_layout？", "Learned {n} modules from {address}": "已从 {address} 学习 {n} 个模块",
    "No logo": "无徽标", "Logo updated": "徽标已更新", "Logo removed": "徽标已删除", "Setup saved": "设置已保存", "Built-in default layout": "内置默认布局",
    "Custom layout": "自定义布局", "{n} DI bits": "{n} 个 DI 位", "{n} DO bits": "{n} 个 DO 位", "{i} in / {o} out words": "{i} 入 / {o} 出 字", "Duplicate": "复制",
    "No modules. Add some below.": "没有模块。请在下方添加。", "{n} module(s)": "{n} 个模块", "matches the profile's expected layout": "与配置文件的预期布局一致",
    "differs from the profile's expected layout": "与配置文件的预期布局不一致", "unsaved changes": "未保存的更改", "process image {aw} words, {db} digital bits": "过程映像 {aw} 字，{db} 数字位",
    "The profile has no expected_layout yet": "配置文件中还没有 expected_layout", "Copied from the profile": "已从配置文件复制",
    "IP address of the node to copy the module list from": "要复制模块列表的节点 IP 地址", "Copied from {address}": "已从 {address} 复制",
    "Go back to the built-in simulated layout? Running simulated nodes restart.": "恢复为内置模拟布局？正在运行的模拟节点将重启。", "Simulator reset to the built-in layout": "模拟器已恢复为内置布局",
    "Saved. Simulated nodes restart with the new modules (rescan them on the Node I/O page).": "已保存。模拟节点将以新模块重启（请在节点 I/O 页面重新扫描）。",
    "5 simulated nodes added": "已添加 5 个模拟节点", "{n} sensor faults": "{n} 个传感器故障", "{n} sensor fault": "{n} 个传感器故障",
    "running": "运行中", "finished": "已完成", "cancelled": "已取消", "interrupted": "已中断", "queued": "排队中", "done": "完成", "error": "错误",
    "WARN": "警告", "INFO": "信息", "at end": "结束时", "throughout": "全程", "connect": "连接", "layout": "布局", "inputs": "输入", "sensor diagnostics": "传感器诊断",
    "digital_outputs": "数字量输出", "analog_outputs": "模拟量输出", "fans": "风扇", "test cases": "测试用例", "safe state": "安全状态", "run": "运行",
    "Broken wire / sensor open": "断线 / 传感器开路", "Short circuit / underrange": "短路 / 低于量程", "Broken wire / below 4 mA": "断线 / 低于 4 mA", "Overrange (> 20 mA)": "超量程（> 20 mA）",
    "RTD reads the 850 °C limit (overrange): open sensor or broken wire": "RTD 读数达到 850 °C 极限（超量程）：传感器开路或断线",
    "RTD reads the -200 °C limit: sensor or wiring short-circuited": "RTD 读数达到 -200 °C 极限：传感器或接线短路",
    "Current below 4 mA: open loop, broken wire or transmitter without power": "电流低于 4 mA：回路开路、断线或变送器未供电",
    "Current above 20 mA: transmitter fault or short to supply": "电流高于 20 mA：变送器故障或与电源短路"
  },
  "de": {
    "Digital input, {n} ch": "Digitaleingang, {n} Kanäle", "Digital output, {n} ch": "Digitalausgang, {n} Kanäle", "Digital I/O, {n} bit": "Digital-E/A, {n} Bit",
    "Node Tester": "Knotentester", "Node I/O": "Knoten-E/A", "Fleet": "Anlage", "Test runs": "Testläufe", "Profile": "Profil",
    "Simulator": "Simulator", "Setup": "Einstellungen", "Language": "Sprache", "Toggle dark mode": "Dunkelmodus umschalten",
    "IP address, host:port, or simulate": "IP-Adresse, Host:Port oder simulate", "Scan K-bus": "K-Bus scannen", "Live I/O": "Live-E/A",
    "All outputs off": "Alle Ausgänge aus", "Simulated healthy node": "Simulierter Knoten: fehlerfrei", "Simulated node: slow fan": "Simulierter Knoten: Lüfter zu langsam",
    "Simulated node: fan not responding": "Simulierter Knoten: Lüfter antwortet nicht", "Simulated node: open PT100 + leak": "Simulierter Knoten: PT100 offen + Leckage",
    "Simulated node: swapped modules": "Simulierter Knoten: Module vertauscht", "Simulated node: K-bus fault (I/O LED blink code 4-6)": "Simulierter Knoten: K-Bus-Fehler (I/O-LED-Blinkcode 4-6)",
    "Digital input": "Digitaleingang", "Digital output": "Digitalausgang", "Analog input": "Analogeingang", "Analog output": "Analogausgang", "Specialty": "Sondermodul",
    "Size": "Größe", "Add node": "Knoten hinzufügen", "Name (e.g. Node 01)": "Name (z. B. Node 01)", "Location / rack": "Standort / Schrank", "Add": "Hinzufügen",
    "Add a range": "Bereich hinzufügen", "Name prefix": "Namenspräfix", "First IP": "Erste IP", "Count": "Anzahl", "Port (502)": "Port (502)", "Add range": "Bereich hinzufügen",
    "Import CSV": "CSV importieren", "name, address, location, notes": "Name, Adresse, Standort, Notizen", "Import": "Importieren", "Check all nodes": "Alle Knoten prüfen",
    "Re-check every node every 5 seconds while this page is open": "Alle Knoten alle 5 Sekunden neu prüfen, solange diese Seite geöffnet ist", "Recheck every 5 s": "Alle 5 s neu prüfen",
    "Adds simulate1..simulate5 (healthy + 4 fault scenarios)": "Fügt simulate1..simulate5 hinzu (fehlerfrei + 4 Fehlerszenarien)", "Add 5 simulated nodes": "5 simulierte Knoten hinzufügen",
    "Test selected nodes…": "Ausgewählte Knoten testen…", "Name": "Name", "Address": "Adresse", "Location": "Standort", "Status": "Status", "Modules": "Module", "Layout": "Aufbau",
    "Run history": "Testlauf-Verlauf", "Started": "Gestartet", "Operator": "Prüfer", "Nodes": "Knoten", "Passed": "Bestanden", "Failed": "Fehlerhaft", "Failures": "Fehler",
    "Warnings": "Warnungen", "Save profile": "Profil speichern", "Reload": "Neu laden", "Load factory default": "Werkseinstellung laden", "Known-good node IP": "IP eines fehlerfreien Knotens",
    "Learn layout from node": "Aufbau vom Knoten übernehmen", "Simulated node modules": "Module des simulierten Knotens", "Copy profile's expected layout": "Soll-Aufbau aus dem Profil übernehmen",
    "Copy from a node…": "Von einem Knoten übernehmen…", "Factory default": "Werkseinstellung", "Save & restart simulated nodes": "Speichern & simulierte Knoten neu starten",
    "sim.help": "Wird von den Adressen <b>simulate</b> … <b>simulate6</b> verwendet (Seite Knoten-E/A und Anlage). Fehlerszenarien gelten weiterhin, wo sie zum Aufbau passen: <b>simulate2</b> Lüfter 3 zu langsam, <b>simulate3</b> Lüfter 2 antwortet nicht, <b>simulate4</b> RTD offen an Modul 5 Kanal 1 + 4–20-mA-Drahtbruch an Modul 6 Kanal 2 + Leckage (DI-Modul 1 Kanal 1), <b>simulate5</b> Module 4 und 6 vertauscht, <b>simulate6</b> K-Bus-Blinkcode 4–6. Simulierte Lüfter folgen den ihnen im Profil zugewiesenen AO-Kanälen.",
    "Preview": "Vorschau", "Module": "Modul", "Type": "Typ", "Process image": "Prozessabbild", "Add module": "Modul hinzufügen", "Site & branding": "Standort & Branding",
    "Site / project name": "Standort- / Projektname", "e.g. Data Center 3 – Cooling": "z. B. Rechenzentrum 3 – Kühlung", "Logo (top right, reports)": "Logo (oben rechts, Berichte)",
    "Remove logo": "Logo entfernen", "PNG or JPG appear in the PDF reports too; SVG/WebP only in the web pages. Max 2 MB.": "PNG oder JPG erscheinen auch in den PDF-Berichten; SVG/WebP nur auf den Webseiten. Max. 2 MB.",
    "Theme": "Design", "Light": "Hell", "Dark": "Dunkel", "(saved in this browser)": "(in diesem Browser gespeichert)",
    "Use the language menu at the top right (saved in this browser).": "Sprachmenü oben rechts verwenden (in diesem Browser gespeichert).",
    "Part numbers shown for digital modules": "Angezeigte Artikelnummern für Digitalmodule",
    "Digital modules only report their channel count and direction, not their article number. Choose which part number the node graphic shows for each kind.": "Digitalmodule melden nur Kanalanzahl und Richtung, nicht ihre Artikelnummer. Legen Sie fest, welche Artikelnummer die Knotengrafik für jede Art anzeigt.",
    "Save setup": "Einstellungen speichern", "Start test sequence": "Testablauf starten",
    "⚠ Every digital output will be switched, analog outputs driven and fans started on the selected nodes. Make sure the equipment is safe to operate.": "⚠ Auf den ausgewählten Knoten werden alle Digitalausgänge geschaltet, Analogausgänge angesteuert und Lüfter gestartet. Stellen Sie sicher, dass die Anlage gefahrlos betrieben werden kann.",
    "Notes": "Notizen", "Cancel": "Abbrechen", "Start test": "Test starten",
    "750-362 Modbus TCP fieldbus coupler": "750-362 Modbus-TCP-Feldbuskoppler", "750-602 potential feed (passive, always right of the coupler)": "750-602 Potentialeinspeisung (passiv, immer rechts neben dem Koppler)",
    "750-600 end module": "750-600 Endmodul", "not readable": "nicht lesbar", "OK · I/O LED green": "OK · I/O-LED grün", "I/O LED blink code {code}": "I/O-LED-Blinkcode {code}",
    "What to do:": "Abhilfe:", "I/O LED: fast red flashing, then {code} red flash(es), then {arg} red flash(es), repeated.": "I/O-LED: schnelles rotes Blinken, dann {code}× rot, dann {arg}× rot, wiederholt.",
    "I/O LED: fast red flashing, then {code} red flash(es), repeated.": "I/O-LED: schnelles rotes Blinken, dann {code}× rot, wiederholt.",
    "Read from registers 0x1020 / 0x1021.": "Gelesen aus Register 0x1020 / 0x1021.", "Switch all digital outputs off and set all analog outputs to 0?": "Alle Digitalausgänge ausschalten und alle Analogausgänge auf 0 setzen?",
    "Enter the node IP address": "IP-Adresse des Knotens eingeben", "Scanning…": "Scanne…", "Scanned {time}": "Gescannt {time}", "Scan failed:": "Scan fehlgeschlagen:",
    "no expected layout": "kein Soll-Aufbau", "matches profile": "entspricht dem Profil", "differs from profile": "weicht vom Profil ab", "Coupler": "Koppler",
    "SIMULATED": "SIMULIERT", "Firmware": "Firmware", "Analog in / out": "Analog Ein / Aus", "words": "Worte", "Digital in / out": "Digital Ein / Aus", "bits": "Bits",
    "Watchdog": "Watchdog", "off": "aus", "Coupler status": "Kopplerstatus", "OFF": "AUS", "Ch": "Kanal", "Raw": "Rohwert", "Value": "Wert", "Sensor": "Sensor",
    "Broken-wire / short-circuit detection:": "Drahtbruch- / Kurzschlusserkennung:", "RTD (850 °C / −200 °C limit)": "RTD (Grenze 850 °C / −200 °C)", "RTD (150 °C / −30 °C limit)": "RTD (Grenze 150 °C / −30 °C)", "4–20 mA status bits": "4–20-mA-Statusbits",
    "Output (raw)": "Ausgang (Rohwert)", "Force": "Forcen", "Set": "Setzen", "Fan monitor": "Lüfterüberwachung", "Slave": "Slave", "Read": "Lesen", "auto": "auto",
    "Raw RTU console": "RTU-Rohkonsole", "Function": "Funktion", "Read holding": "Holding lesen", "Read input": "Input lesen", "Write single": "Einzeln schreiben",
    "Write multiple": "Mehrere schreiben", "Register": "Register", "Count / value(s)": "Anzahl / Wert(e)", "Count for reads; value or comma separated values for writes": "Anzahl beim Lesen; Wert oder kommagetrennte Werte beim Schreiben",
    "Send RTU request": "RTU-Anfrage senden", "Init module": "Modul initialisieren", "Swap PI byte order": "PA-Bytereihenfolge tauschen", "Point": "Datenpunkt", "Module initialized": "Modul initialisiert",
    "ON": "EIN", "OK": "OK", "Live": "Live", "online": "online", "offline": "offline", "no profile": "kein Profil", "mismatch": "Abweichung", "Open I/O": "E/A öffnen",
    "Edit": "Bearbeiten", "No nodes yet. Add them above.": "Noch keine Knoten. Oben hinzufügen.", "Remove {name} ({address})?": "{name} ({address}) entfernen?",
    "{n} node(s)": "{n} Knoten", "{n} node(s) added": "{n} Knoten hinzugefügt", "{n} node(s) imported": "{n} Knoten importiert", "Checking all nodes…": "Prüfe alle Knoten…",
    "{on}/{total} online · checked {time}": "{on}/{total} online · geprüft {time}", "Select the nodes to test": "Zu testende Knoten auswählen", "{n} node(s):": "{n} Knoten:",
    "Open": "Öffnen", "No test runs yet. Start one from the Fleet tab.": "Noch keine Testläufe. Starten Sie einen über die Seite „Anlage“.", "Node": "Knoten", "State": "Zustand",
    "Current step": "Aktueller Schritt", "Pass": "Bestanden", "Fail": "Fehler", "Warn": "Warnung", "Step": "Schritt", "Item": "Prüfpunkt", "Expected": "Soll", "Actual": "Ist",
    "Problem": "Problem", "No problems so far.": "Bisher keine Probleme.", "No problems found.": "Keine Probleme gefunden.", "Run": "Testlauf", "Cancel run": "Testlauf abbrechen",
    "PDF punch list": "PDF-Mängelliste", "PDF full results": "PDF-Gesamtergebnis", "Printable punch list": "Druckbare Mängelliste", "Punch list CSV": "Mängelliste CSV",
    "All results CSV": "Alle Ergebnisse CSV", "Full report": "Vollständiger Bericht", "Nodes with faults": "Knoten mit Fehlern", "Broken wire / short circuit on assigned analog inputs": "Drahtbruch / Kurzschluss an zugewiesenen Analogeingängen",
    "Sensor faults": "Sensorfehler", "Profile test cases": "Testfälle aus dem Profil", "burn-in · {n} cycles": "Dauertest · {n} Zyklen", "Test cases passed": "Testfälle bestanden",
    "Punch list": "Mängelliste", "Cancel this run? Nodes will be put in safe state.": "Diesen Testlauf abbrechen? Die Knoten werden in den sicheren Zustand versetzt.", "Test cases": "Testfälle",
    "{ok}/{n} passed": "{ok}/{n} bestanden", "Case": "Testfall", "Cycle": "Zyklus", "Result": "Ergebnis", "Pass rate": "Bestehensquote", "PASS": "BESTANDEN", "FAIL": "FEHLER",
    "cycle": "Zyklus", "hold": "Haltezeit", "settle": "Einschwingen", "Pass criteria": "Prüfkriterien", "Measured": "Gemessen", "no expectations": "keine Prüfkriterien", "Fingerprint": "Signalverlauf",
    "hover for values · dashed = pass limit": "Werte per Mauszeiger · gestrichelt = Grenzwert", "No samples recorded.": "Keine Messwerte aufgezeichnet.",
    "Replace the editor contents with the factory default profile? (Not saved until you click Save.)": "Editorinhalt durch das Werksprofil ersetzen? (Wird erst mit „Speichern“ gespeichert.)",
    "Saved {time}": "Gespeichert {time}", "Profile saved": "Profil gespeichert", "Enter the IP of a known-good node": "IP eines fehlerfreien Knotens eingeben",
    "Overwrite expected_layout with the modules found on {address}?": "expected_layout mit den auf {address} gefundenen Modulen überschreiben?", "Learned {n} modules from {address}": "{n} Module von {address} übernommen",
    "No logo": "Kein Logo", "Logo updated": "Logo aktualisiert", "Logo removed": "Logo entfernt", "Setup saved": "Einstellungen gespeichert", "Built-in default layout": "Integrierter Standardaufbau",
    "Custom layout": "Eigener Aufbau", "{n} DI bits": "{n} DI-Bits", "{n} DO bits": "{n} DO-Bits", "{i} in / {o} out words": "{i} Ein- / {o} Ausgangsworte", "Duplicate": "Duplizieren",
    "No modules. Add some below.": "Keine Module. Unten hinzufügen.", "{n} module(s)": "{n} Modul(e)", "matches the profile's expected layout": "entspricht dem Soll-Aufbau im Profil",
    "differs from the profile's expected layout": "weicht vom Soll-Aufbau im Profil ab", "unsaved changes": "ungespeicherte Änderungen", "process image {aw} words, {db} digital bits": "Prozessabbild {aw} Worte, {db} Digitalbits",
    "The profile has no expected_layout yet": "Das Profil hat noch kein expected_layout", "Copied from the profile": "Aus dem Profil übernommen",
    "IP address of the node to copy the module list from": "IP-Adresse des Knotens, dessen Modulliste übernommen werden soll", "Copied from {address}": "Von {address} übernommen",
    "Go back to the built-in simulated layout? Running simulated nodes restart.": "Zum integrierten Simulationsaufbau zurückkehren? Laufende simulierte Knoten starten neu.", "Simulator reset to the built-in layout": "Simulator auf integrierten Aufbau zurückgesetzt",
    "Saved. Simulated nodes restart with the new modules (rescan them on the Node I/O page).": "Gespeichert. Simulierte Knoten starten mit den neuen Modulen neu (auf der Seite Knoten-E/A neu scannen).",
    "5 simulated nodes added": "5 simulierte Knoten hinzugefügt", "{n} sensor faults": "{n} Sensorfehler", "{n} sensor fault": "{n} Sensorfehler",
    "running": "läuft", "finished": "abgeschlossen", "cancelled": "abgebrochen", "interrupted": "unterbrochen", "queued": "wartet", "done": "fertig", "error": "Fehler",
    "WARN": "WARNUNG", "INFO": "INFO", "at end": "am Ende", "throughout": "durchgehend", "connect": "Verbindung", "layout": "Aufbau", "inputs": "Eingänge", "sensor diagnostics": "Sensordiagnose",
    "digital_outputs": "Digitalausgänge", "analog_outputs": "Analogausgänge", "fans": "Lüfter", "test cases": "Testfälle", "safe state": "Sicherer Zustand", "run": "Testlauf",
    "Broken wire / sensor open": "Drahtbruch / Sensor offen", "Short circuit / underrange": "Kurzschluss / Messbereichsunterschreitung", "Broken wire / below 4 mA": "Drahtbruch / unter 4 mA", "Overrange (> 20 mA)": "Messbereichsüberschreitung (> 20 mA)",
    "RTD reads the 850 °C limit (overrange): open sensor or broken wire": "RTD zeigt die 850-°C-Grenze (Überschreitung): Sensor offen oder Drahtbruch",
    "RTD reads the -200 °C limit: sensor or wiring short-circuited": "RTD zeigt die −200-°C-Grenze: Sensor oder Verdrahtung kurzgeschlossen",
    "Current below 4 mA: open loop, broken wire or transmitter without power": "Strom unter 4 mA: offener Stromkreis, Drahtbruch oder Messumformer ohne Versorgung",
    "Current above 20 mA: transmitter fault or short to supply": "Strom über 20 mA: Messumformerfehler oder Schluss gegen Versorgung"
  },
  "es": {
    "Digital input, {n} ch": "Entrada digital, {n} canales", "Digital output, {n} ch": "Salida digital, {n} canales", "Digital I/O, {n} bit": "E/S digital, {n} bits",
    "Node Tester": "Probador de nodos", "Node I/O": "E/S del nodo", "Fleet": "Flota", "Test runs": "Ejecuciones", "Profile": "Perfil",
    "Simulator": "Simulador", "Setup": "Configuración", "Language": "Idioma", "Toggle dark mode": "Cambiar modo oscuro",
    "IP address, host:port, or simulate": "Dirección IP, host:puerto o simulate", "Scan K-bus": "Escanear K-bus", "Live I/O": "E/S en vivo",
    "All outputs off": "Apagar todas las salidas", "Simulated healthy node": "Nodo simulado: sin fallos", "Simulated node: slow fan": "Nodo simulado: ventilador lento",
    "Simulated node: fan not responding": "Nodo simulado: ventilador sin respuesta", "Simulated node: open PT100 + leak": "Nodo simulado: PT100 abierta + fuga",
    "Simulated node: swapped modules": "Nodo simulado: módulos intercambiados", "Simulated node: K-bus fault (I/O LED blink code 4-6)": "Nodo simulado: fallo de K-bus (código de parpadeo LED I/O 4-6)",
    "Digital input": "Entrada digital", "Digital output": "Salida digital", "Analog input": "Entrada analógica", "Analog output": "Salida analógica", "Specialty": "Especial",
    "Size": "Tamaño", "Add node": "Añadir nodo", "Name (e.g. Node 01)": "Nombre (p. ej. Node 01)", "Location / rack": "Ubicación / armario", "Add": "Añadir",
    "Add a range": "Añadir un rango", "Name prefix": "Prefijo del nombre", "First IP": "Primera IP", "Count": "Cantidad", "Port (502)": "Puerto (502)", "Add range": "Añadir rango",
    "Import CSV": "Importar CSV", "name, address, location, notes": "nombre, dirección, ubicación, notas", "Import": "Importar", "Check all nodes": "Comprobar todos los nodos",
    "Re-check every node every 5 seconds while this page is open": "Volver a comprobar todos los nodos cada 5 segundos mientras esta página esté abierta", "Recheck every 5 s": "Comprobar cada 5 s",
    "Adds simulate1..simulate5 (healthy + 4 fault scenarios)": "Añade simulate1..simulate5 (sin fallos + 4 escenarios de fallo)", "Add 5 simulated nodes": "Añadir 5 nodos simulados",
    "Test selected nodes…": "Probar nodos seleccionados…", "Name": "Nombre", "Address": "Dirección", "Location": "Ubicación", "Status": "Estado", "Modules": "Módulos", "Layout": "Disposición",
    "Run history": "Historial de ejecuciones", "Started": "Inicio", "Operator": "Operador", "Nodes": "Nodos", "Passed": "Correctos", "Failed": "Con fallos", "Failures": "Fallos",
    "Warnings": "Advertencias", "Save profile": "Guardar perfil", "Reload": "Recargar", "Load factory default": "Cargar valores de fábrica", "Known-good node IP": "IP de un nodo correcto",
    "Learn layout from node": "Aprender disposición del nodo", "Simulated node modules": "Módulos del nodo simulado", "Copy profile's expected layout": "Copiar la disposición esperada del perfil",
    "Copy from a node…": "Copiar de un nodo…", "Factory default": "Valores de fábrica", "Save & restart simulated nodes": "Guardar y reiniciar nodos simulados",
    "sim.help": "Lo usan las direcciones <b>simulate</b> … <b>simulate6</b> (página E/S del nodo y flota). Los escenarios de fallo se siguen aplicando donde encajan con la disposición: <b>simulate2</b> ventilador 3 lento, <b>simulate3</b> ventilador 2 sin respuesta, <b>simulate4</b> RTD abierta en módulo 5 canal 1 + cable 4–20 mA roto en módulo 6 canal 2 + fuga (módulo DI 1 canal 1), <b>simulate5</b> módulos 4 y 6 intercambiados, <b>simulate6</b> código de parpadeo K-bus 4–6. Los ventiladores simulados siguen los canales AO asignados en el perfil.",
    "Preview": "Vista previa", "Module": "Módulo", "Type": "Tipo", "Process image": "Imagen de proceso", "Add module": "Añadir módulo", "Site & branding": "Sitio e identidad",
    "Site / project name": "Nombre del sitio / proyecto", "e.g. Data Center 3 – Cooling": "p. ej. Centro de datos 3 – Refrigeración", "Logo (top right, reports)": "Logotipo (arriba a la derecha, informes)",
    "Remove logo": "Quitar logotipo", "PNG or JPG appear in the PDF reports too; SVG/WebP only in the web pages. Max 2 MB.": "PNG o JPG también aparecen en los informes PDF; SVG/WebP solo en las páginas web. Máx. 2 MB.",
    "Theme": "Tema", "Light": "Claro", "Dark": "Oscuro", "(saved in this browser)": "(guardado en este navegador)",
    "Use the language menu at the top right (saved in this browser).": "Use el menú de idioma arriba a la derecha (guardado en este navegador).",
    "Part numbers shown for digital modules": "Referencias mostradas para módulos digitales",
    "Digital modules only report their channel count and direction, not their article number. Choose which part number the node graphic shows for each kind.": "Los módulos digitales solo informan del número de canales y la dirección, no de su referencia. Elija qué referencia muestra el gráfico del nodo para cada tipo.",
    "Save setup": "Guardar configuración", "Start test sequence": "Iniciar secuencia de prueba",
    "⚠ Every digital output will be switched, analog outputs driven and fans started on the selected nodes. Make sure the equipment is safe to operate.": "⚠ En los nodos seleccionados se conmutarán todas las salidas digitales, se accionarán las salidas analógicas y se arrancarán los ventiladores. Asegúrese de que el equipo puede funcionar con seguridad.",
    "Notes": "Notas", "Cancel": "Cancelar", "Start test": "Iniciar prueba",
    "750-362 Modbus TCP fieldbus coupler": "Acoplador de bus de campo Modbus TCP 750-362", "750-602 potential feed (passive, always right of the coupler)": "750-602 alimentación de potencial (pasivo, siempre a la derecha del acoplador)",
    "750-600 end module": "750-600 módulo final", "not readable": "no legible", "OK · I/O LED green": "OK · LED I/O verde", "I/O LED blink code {code}": "Código de parpadeo LED I/O {code}",
    "What to do:": "Qué hacer:", "I/O LED: fast red flashing, then {code} red flash(es), then {arg} red flash(es), repeated.": "LED I/O: parpadeo rojo rápido, luego {code} destello(s) rojo(s), luego {arg} destello(s) rojo(s), repetido.",
    "I/O LED: fast red flashing, then {code} red flash(es), repeated.": "LED I/O: parpadeo rojo rápido, luego {code} destello(s) rojo(s), repetido.",
    "Read from registers 0x1020 / 0x1021.": "Leído de los registros 0x1020 / 0x1021.", "Switch all digital outputs off and set all analog outputs to 0?": "¿Apagar todas las salidas digitales y poner todas las salidas analógicas a 0?",
    "Enter the node IP address": "Introduzca la dirección IP del nodo", "Scanning…": "Escaneando…", "Scanned {time}": "Escaneado {time}", "Scan failed:": "Error de escaneo:",
    "no expected layout": "sin disposición esperada", "matches profile": "coincide con el perfil", "differs from profile": "difiere del perfil", "Coupler": "Acoplador",
    "SIMULATED": "SIMULADO", "Firmware": "Firmware", "Analog in / out": "Analógico ent. / sal.", "words": "palabras", "Digital in / out": "Digital ent. / sal.", "bits": "bits",
    "Watchdog": "Watchdog", "off": "desactivado", "Coupler status": "Estado del acoplador", "OFF": "APAG.", "Ch": "Canal", "Raw": "Bruto", "Value": "Valor", "Sensor": "Sensor",
    "Broken-wire / short-circuit detection:": "Detección de rotura de cable / cortocircuito:", "RTD (850 °C / −200 °C limit)": "RTD (límite 850 °C / −200 °C)", "RTD (150 °C / −30 °C limit)": "RTD (límite 150 °C / −30 °C)", "4–20 mA status bits": "bits de estado 4–20 mA",
    "Output (raw)": "Salida (bruto)", "Force": "Forzar", "Set": "Ajustar", "Fan monitor": "Monitor de ventiladores", "Slave": "Esclavo", "Read": "Leer", "auto": "auto",
    "Raw RTU console": "Consola RTU directa", "Function": "Función", "Read holding": "Leer holding", "Read input": "Leer input", "Write single": "Escribir uno",
    "Write multiple": "Escribir varios", "Register": "Registro", "Count / value(s)": "Cantidad / valor(es)", "Count for reads; value or comma separated values for writes": "Cantidad para lecturas; valor o valores separados por comas para escrituras",
    "Send RTU request": "Enviar petición RTU", "Init module": "Inicializar módulo", "Swap PI byte order": "Invertir orden de bytes de la IP", "Point": "Punto", "Module initialized": "Módulo inicializado",
    "ON": "ENC.", "OK": "OK", "Live": "En vivo", "online": "en línea", "offline": "sin conexión", "no profile": "sin perfil", "mismatch": "no coincide", "Open I/O": "Abrir E/S",
    "Edit": "Editar", "No nodes yet. Add them above.": "Aún no hay nodos. Añádalos arriba.", "Remove {name} ({address})?": "¿Eliminar {name} ({address})?",
    "{n} node(s)": "{n} nodo(s)", "{n} node(s) added": "{n} nodo(s) añadido(s)", "{n} node(s) imported": "{n} nodo(s) importado(s)", "Checking all nodes…": "Comprobando todos los nodos…",
    "{on}/{total} online · checked {time}": "{on}/{total} en línea · comprobado {time}", "Select the nodes to test": "Seleccione los nodos a probar", "{n} node(s):": "{n} nodo(s):",
    "Open": "Abrir", "No test runs yet. Start one from the Fleet tab.": "Aún no hay ejecuciones. Inicie una desde la pestaña Flota.", "Node": "Nodo", "State": "Estado",
    "Current step": "Paso actual", "Pass": "Correcto", "Fail": "Fallo", "Warn": "Advert.", "Step": "Paso", "Item": "Elemento", "Expected": "Esperado", "Actual": "Real",
    "Problem": "Problema", "No problems so far.": "Sin problemas por ahora.", "No problems found.": "No se encontraron problemas.", "Run": "Ejecución", "Cancel run": "Cancelar ejecución",
    "PDF punch list": "PDF lista de pendientes", "PDF full results": "PDF resultados completos", "Printable punch list": "Lista de pendientes imprimible", "Punch list CSV": "Lista de pendientes CSV",
    "All results CSV": "Todos los resultados CSV", "Full report": "Informe completo", "Nodes with faults": "Nodos con fallos", "Broken wire / short circuit on assigned analog inputs": "Rotura de cable / cortocircuito en entradas analógicas asignadas",
    "Sensor faults": "Fallos de sensor", "Profile test cases": "Casos de prueba del perfil", "burn-in · {n} cycles": "prueba de quemado · {n} ciclos", "Test cases passed": "Casos de prueba superados",
    "Punch list": "Lista de pendientes", "Cancel this run? Nodes will be put in safe state.": "¿Cancelar esta ejecución? Los nodos se pondrán en estado seguro.", "Test cases": "Casos de prueba",
    "{ok}/{n} passed": "{ok}/{n} superados", "Case": "Caso", "Cycle": "Ciclo", "Result": "Resultado", "Pass rate": "Tasa de éxito", "PASS": "OK", "FAIL": "FALLO",
    "cycle": "ciclo", "hold": "espera", "settle": "estabilización", "Pass criteria": "Criterios de aprobación", "Measured": "Medido", "no expectations": "sin criterios", "Fingerprint": "Huella de señales",
    "hover for values · dashed = pass limit": "pase el ratón para ver valores · discontinua = límite", "No samples recorded.": "No se registraron muestras.",
    "Replace the editor contents with the factory default profile? (Not saved until you click Save.)": "¿Reemplazar el contenido del editor por el perfil de fábrica? (No se guarda hasta pulsar Guardar.)",
    "Saved {time}": "Guardado {time}", "Profile saved": "Perfil guardado", "Enter the IP of a known-good node": "Introduzca la IP de un nodo correcto",
    "Overwrite expected_layout with the modules found on {address}?": "¿Sobrescribir expected_layout con los módulos encontrados en {address}?", "Learned {n} modules from {address}": "{n} módulos aprendidos de {address}",
    "No logo": "Sin logotipo", "Logo updated": "Logotipo actualizado", "Logo removed": "Logotipo eliminado", "Setup saved": "Configuración guardada", "Built-in default layout": "Disposición predeterminada integrada",
    "Custom layout": "Disposición personalizada", "{n} DI bits": "{n} bits DI", "{n} DO bits": "{n} bits DO", "{i} in / {o} out words": "{i} palabras ent. / {o} sal.", "Duplicate": "Duplicar",
    "No modules. Add some below.": "No hay módulos. Añádalos abajo.", "{n} module(s)": "{n} módulo(s)", "matches the profile's expected layout": "coincide con la disposición esperada del perfil",
    "differs from the profile's expected layout": "difiere de la disposición esperada del perfil", "unsaved changes": "cambios sin guardar", "process image {aw} words, {db} digital bits": "imagen de proceso {aw} palabras, {db} bits digitales",
    "The profile has no expected_layout yet": "El perfil aún no tiene expected_layout", "Copied from the profile": "Copiado del perfil",
    "IP address of the node to copy the module list from": "Dirección IP del nodo del que copiar la lista de módulos", "Copied from {address}": "Copiado de {address}",
    "Go back to the built-in simulated layout? Running simulated nodes restart.": "¿Volver a la disposición simulada integrada? Los nodos simulados en marcha se reinician.", "Simulator reset to the built-in layout": "Simulador restablecido a la disposición integrada",
    "Saved. Simulated nodes restart with the new modules (rescan them on the Node I/O page).": "Guardado. Los nodos simulados se reinician con los nuevos módulos (vuelva a escanearlos en la página E/S del nodo).",
    "5 simulated nodes added": "5 nodos simulados añadidos", "{n} sensor faults": "{n} fallos de sensor", "{n} sensor fault": "{n} fallo de sensor",
    "running": "en curso", "finished": "finalizada", "cancelled": "cancelada", "interrupted": "interrumpida", "queued": "en cola", "done": "terminado", "error": "error",
    "WARN": "ADVERT.", "INFO": "INFO", "at end": "al final", "throughout": "durante todo", "connect": "conexión", "layout": "disposición", "inputs": "entradas", "sensor diagnostics": "diagnóstico de sensores",
    "digital_outputs": "salidas digitales", "analog_outputs": "salidas analógicas", "fans": "ventiladores", "test cases": "casos de prueba", "safe state": "estado seguro", "run": "ejecución",
    "Broken wire / sensor open": "Cable roto / sensor abierto", "Short circuit / underrange": "Cortocircuito / bajo rango", "Broken wire / below 4 mA": "Cable roto / por debajo de 4 mA", "Overrange (> 20 mA)": "Sobre rango (> 20 mA)",
    "RTD reads the 850 °C limit (overrange): open sensor or broken wire": "La RTD marca el límite de 850 °C (sobre rango): sensor abierto o cable roto",
    "RTD reads the -200 °C limit: sensor or wiring short-circuited": "La RTD marca el límite de −200 °C: sensor o cableado en cortocircuito",
    "Current below 4 mA: open loop, broken wire or transmitter without power": "Corriente por debajo de 4 mA: lazo abierto, cable roto o transmisor sin alimentación",
    "Current above 20 mA: transmitter fault or short to supply": "Corriente por encima de 20 mA: fallo del transmisor o cortocircuito a la alimentación"
  }
}/*END*/;

const I18N = (function () {
  const q = new URLSearchParams(location.search).get("lang");
  if (q && I18N_LANGS[q]) localStorage.setItem("lang", q);
  let lang = localStorage.getItem("lang");
  if (!lang) {
    const nav = (navigator.language || "en").slice(0, 2).toLowerCase();
    lang = I18N_LANGS[nav] ? nav : "en";
  }
  if (!I18N_LANGS[lang]) lang = "en";
  return { lang, locale: I18N_LOCALES[lang] };
})();
document.documentElement.lang = I18N.lang;

function i18nNorm(s) { return String(s).replace(/\s+/g, " ").trim(); }

function t(key, vars) {
  const k = i18nNorm(key);
  let s = (I18N_DICT[I18N.lang] || {})[k] ?? (I18N_DICT.en || {})[k] ?? k;
  if (vars) s = s.replace(/\{(\w+)\}/g, (m, n) => (n in vars ? vars[n] : m));
  return s;
}

function applyI18n(root = document) {
  root.querySelectorAll("[data-i18n]").forEach(el => {
    if (!el.dataset.i18nKey) el.dataset.i18nKey = i18nNorm(el.textContent);
    el.textContent = t(el.dataset.i18nKey);
  });
  root.querySelectorAll("[data-i18n-ph]").forEach(el => {
    if (!el.dataset.i18nPh) el.dataset.i18nPh = el.getAttribute("placeholder") || "";
    el.setAttribute("placeholder", t(el.dataset.i18nPh));
  });
  root.querySelectorAll("[data-i18n-title]").forEach(el => {
    if (!el.dataset.i18nTitleKey) el.dataset.i18nTitleKey = el.getAttribute("title") || "";
    el.setAttribute("title", t(el.dataset.i18nTitleKey));
  });
  if (I18N.lang !== "en") {
    root.querySelectorAll("[data-i18n-html]").forEach(el => {
      const v = (I18N_DICT[I18N.lang] || {})[el.dataset.i18nHtml];
      if (v) el.innerHTML = v;    // trusted, static dictionary text
    });
  }
}

document.addEventListener("DOMContentLoaded", () => {
  applyI18n();
  const sel = document.getElementById("lang-select");
  if (sel) {
    sel.value = I18N.lang;
    sel.addEventListener("change", () => {
      localStorage.setItem("lang", sel.value);
      location.reload();          // every page part re-renders in the new language
    });
  }
});
