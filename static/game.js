(() => {
 "use strict";
 const $=id=>document.getElementById(id), room=document.body.dataset.room;
 const params=new URLSearchParams(location.search), name=params.get("name")||sessionStorage.getItem("dg_name")||"بازیکن";
 const socket=io({transports:["websocket","polling"]}), canvas=$("board"), ctx=canvas.getContext("2d");
 let state=null, canDraw=false, drawing=false, last=null, color="#172033", size=6, tool="pen", sound=true, audio=null, renderedChat=new Set(), strokes=[];
 const toast=$("toast");
 function notify(msg){toast.textContent=msg;toast.classList.add("show");clearTimeout(notify.timer);notify.timer=setTimeout(()=>toast.classList.remove("show"),2600)}
 function beep(f=600){if(!sound)return;try{audio??=new AudioContext();const o=audio.createOscillator(),g=audio.createGain();o.frequency.value=f;g.gain.value=.07;g.gain.exponentialRampToValueAtTime(.001,audio.currentTime+.16);o.connect(g);g.connect(audio.destination);o.start();o.stop(audio.currentTime+.16)}catch(e){}}
 const fa=n=>String(n).replace(/\d/g,d=>"۰۱۲۳۴۵۶۷۸۹"[+d]);
 function fitCanvas(){
   const rect=canvas.getBoundingClientRect(), dpr=Math.min(devicePixelRatio||1,2);
   const old=strokes.slice();canvas.width=Math.max(1,Math.round(rect.width*dpr));canvas.height=Math.max(1,Math.round(rect.height*dpr));
   ctx.setTransform(dpr,0,0,dpr,0,0);ctx.lineCap="round";ctx.lineJoin="round";replay(old);
 }
 function paint(s){
   const w=canvas.clientWidth,h=canvas.clientHeight;
   ctx.save();ctx.strokeStyle=s.tool==="eraser"?"#ffffff":s.color;ctx.lineWidth=s.size;ctx.beginPath();
   ctx.moveTo(s.x1*w,s.y1*h);ctx.lineTo(s.x2*w,s.y2*h);ctx.stroke();ctx.restore();
 }
 function replay(list){ctx.clearRect(0,0,canvas.clientWidth,canvas.clientHeight);list.forEach(paint)}
 const pos=e=>{const r=canvas.getBoundingClientRect();return{x:Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),y:Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))}};
 function down(e){if(!canDraw)return;e.preventDefault();canvas.setPointerCapture?.(e.pointerId);drawing=true;last=pos(e)}
 function move(e){if(!drawing||!canDraw)return;e.preventDefault();const p=pos(e);if(Math.hypot(p.x-last.x,p.y-last.y)<.001)return;
   const s={x1:last.x,y1:last.y,x2:p.x,y2:p.y,color,size,tool};paint(s);strokes.push(s);socket.emit("draw",{room,...s});last=p}
 function up(){drawing=false;last=null}
 canvas.addEventListener("pointerdown",down);canvas.addEventListener("pointermove",move);canvas.addEventListener("pointerup",up);canvas.addEventListener("pointercancel",up);canvas.addEventListener("lostpointercapture",up);
 new ResizeObserver(fitCanvas).observe(canvas.parentElement);
 function drawPlayerList(players){
   $("player-count").textContent=fa(players.length);$("players-list").replaceChildren();
   [...players].sort((a,b)=>b.score-a.score).forEach((p,i)=>{
    const li=document.createElement("li");li.className="player-row";
    const rank=document.createElement("span");rank.className="rank";rank.textContent=["①","②","③"][i]||fa(i+1);
    const avatar=document.createElement("span");avatar.className="avatar";avatar.textContent=(p.name||"?").slice(0,1);
    const info=document.createElement("span");info.className="player-info";const nm=document.createElement("b");nm.textContent=p.name;const tag=document.createElement("small");tag.textContent=p.is_drawer?"در حال نقاشی":p.is_host?"میزبان":"بازیکن";info.append(nm,tag);
    const score=document.createElement("strong");score.className="score";score.textContent=fa(p.score);
    li.append(rank,avatar,info,score);$("players-list").append(li);
   });
 }
 function renderChat(items){
   items.forEach(m=>{if(renderedChat.has(m.id))return;renderedChat.add(m.id);
    const row=document.createElement("div");row.className="chat-message "+(m.kind||"");
    if(m.name){const n=document.createElement("b");n.textContent=m.name+" ";row.append(n)}
    const t=document.createElement("span");t.textContent=m.text;row.append(t);$("chat-log").append(row);
    if(m.kind==="correct"){beep(880);notify(m.text)}
   });
   if($("chat-log").lastElementChild)$("chat-log").scrollTop=$("chat-log").scrollHeight;
 }
 function render(s){
   state=s;canDraw=!!s.is_drawer&&s.round_active;
   $("toolbar").hidden=!canDraw;$("host-panel").hidden=!s.is_host||s.state!=="lobby";
   $("round-label").textContent=s.state==="lobby"?"سالن انتظار":s.state==="finished"?"پایان بازی":`دور ${fa(s.round)} از ${fa(s.max_rounds)}`;
   $("timer").textContent=s.round_active?`${fa(Math.floor(s.remaining/60)).padStart(2,"۰")}:${fa(s.remaining%60).padStart(2,"۰")}`:s.state==="lobby"&&s.countdown?`شروع ${fa(s.countdown)}`:"--:--";
   $("word-label").textContent=s.is_drawer?"کلمه مخفی تو":"راهنمای کلمه";
   $("word-hint").textContent=s.is_drawer?(s.your_word||"—"):s.hint|| (s.state==="lobby"?"منتظر شروع بازی":"در حال حدس زدن...");
   $("drawer-badge").textContent=s.players.find(p=>p.is_drawer)?.name?`نقاش: ${s.players.find(p=>p.is_drawer).name}`:"نوبت نقاشی: —";
   $("drawer-word").hidden=!s.is_drawer||!s.round_active;$("drawer-word").textContent=s.is_drawer&&s.round_active?`کلمه تو: ${s.your_word}`:"";
   $("canvas-hint").hidden=s.round_active;
   $("guess-input").disabled=s.is_drawer||!s.round_active;$("guess-send").disabled=s.is_drawer||!s.round_active;
   $("guess-input").placeholder=s.is_drawer?"نقاش نمی‌تواند حدس بزند":"حدس خودت را اینجا بنویس...";
   $("skip-btn").hidden=!s.is_drawer||!s.round_active||s.skip_used;
   drawPlayerList(s.players);renderChat(s.chat||[]);
   if(s.strokes&&JSON.stringify(s.strokes)!==JSON.stringify(strokes)){strokes=s.strokes;replay(strokes)}
   if(s.state==="lobby"&&s.is_host){$("round-time").value=s.settings.round_time;$("rounds").value=s.settings.rounds;$("hint-toggle").checked=s.settings.hint}
   if(s.state==="finished")showEnd(s.players);
   else $("end-modal").hidden=true;
 }
 function showEnd(players){$("end-modal").hidden=false;$("final-list").replaceChildren();[...players].sort((a,b)=>b.score-a.score).forEach((p,i)=>{const li=document.createElement("li");li.textContent=`${["🥇","🥈","🥉"][i]||fa(i+1)}  ${p.name} — ${fa(p.score)} امتیاز`;$("final-list").append(li)})}
 socket.on("connect",()=>socket.emit("join",{room,name}));
 socket.on("connect_error",()=>notify("اتصال به سرور قطع است؛ آدرس میزبان را بررسی کن."));
 socket.on("join_error",d=>notify(d.text));socket.on("notice",d=>notify(d.text));
 socket.on("state",render);socket.on("draw_data",s=>{strokes.push(s);paint(s)});
 socket.on("board_clear",()=>{strokes=[];replay(strokes)});
 socket.on("board_sync",d=>{strokes=d.strokes||[];replay(strokes)});
 function sendGuess(){const v=$("guess-input").value.trim();if(!v)return;socket.emit("guess",{room,text:v});$("guess-input").value=""}
 $("guess-send").onclick=sendGuess;$("guess-input").addEventListener("keydown",e=>{if(e.key==="Enter")sendGuess()});
 $("colors").addEventListener("click",e=>{const b=e.target.closest(".swatch");if(!b)return;color=b.dataset.color;document.querySelectorAll(".swatch").forEach(x=>x.classList.toggle("active",x===b));document.querySelector('[data-tool="pen"]').click()});
 document.querySelectorAll(".tool-btn[data-tool]").forEach(b=>b.onclick=()=>{tool=b.dataset.tool;document.querySelectorAll(".tool-btn[data-tool]").forEach(x=>x.classList.toggle("active",x===b))});
 $("brush-size").onchange=e=>size=+e.target.value;
 $("undo-btn").onclick=()=>socket.emit("undo",{room});$("clear-btn").onclick=()=>{if(confirm("تمام نقاشی‌های این دور پاک شود؟"))socket.emit("clear_board",{room})};
 $("skip-btn").onclick=()=>socket.emit("skip_word",{room});
 $("start-btn").onclick=()=>socket.emit("start_game",{room});
 $("save-settings").onclick=()=>socket.emit("settings",{room,round_time:$("round-time").value,rounds:$("rounds").value,hint:$("hint-toggle").checked});
 $("again-btn").onclick=()=>socket.emit("play_again",{room});
 $("chat-send").onclick=sendChat;$("chat-input").addEventListener("keydown",e=>{if(e.key==="Enter")sendChat()});
 function sendChat(){const v=$("chat-input").value.trim();if(v){socket.emit("chat",{room,text:v});$("chat-input").value=""}}
 $("copy-code").onclick=async()=>{try{await navigator.clipboard.writeText(room);notify("کد اتاق کپی شد.")}catch(e){notify("کد اتاق: "+room)}};
 $("leave-btn").onclick=()=>{if(confirm("از اتاق خارج شوی؟"))location.href="/"};
 $("sound-btn").onclick=()=>{sound=!sound;$("sound-btn").textContent=sound?"♫":"♩";notify(sound?"صدا روشن شد":"صدا خاموش شد");if(sound)beep()};
 document.querySelectorAll(".mobile-panels button").forEach(b=>b.onclick=()=>$(b.dataset.panel).scrollIntoView({behavior:"smooth",block:"nearest"}));
 window.addEventListener("beforeunload",()=>socket.disconnect());
 fitCanvas();
})();
