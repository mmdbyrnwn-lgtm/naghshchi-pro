(() => {
 const socket=io({transports:["websocket","polling"]});
 const $=id=>document.getElementById(id), toast=$("toast");
 function notify(t){toast.textContent=t;toast.classList.add("show");clearTimeout(notify.timer);notify.timer=setTimeout(()=>toast.classList.remove("show"),2600)}
 function go(code,name){location.href=`/room/${code}?name=${encodeURIComponent(name)}`}
 $("create-btn").onclick=()=>{const name=$("create-name").value.trim();if(!name)return notify("اول نام نمایشی‌ات را وارد کن.");sessionStorage.setItem("dg_name",name);socket.emit("create_room",{name})};
 $("join-btn").onclick=()=>{const name=$("join-name").value.trim(),code=$("room-code").value.trim().toUpperCase();if(!name||code.length!==6)return notify("نام و کد شش‌رقمی را کامل وارد کن.");sessionStorage.setItem("dg_name",name);go(code,name)};
 $("room-code").addEventListener("input",e=>e.target.value=e.target.value.toUpperCase().replace(/[^A-HJ-NP-Z2-9]/g,""));
 socket.on("created",d=>go(d.room,sessionStorage.getItem("dg_name")||"بازیکن"));
 socket.on("notice",d=>notify(d.text));
 socket.on("connect_error",()=>notify("ارتباط با میزبان برقرار نشد."));
 const params=new URLSearchParams(location.search);if(params.get("room"))$("room-code").value=params.get("room").toUpperCase();
 const remembered=sessionStorage.getItem("dg_name");if(remembered){$("create-name").value=remembered;$("join-name").value=remembered}
})();
