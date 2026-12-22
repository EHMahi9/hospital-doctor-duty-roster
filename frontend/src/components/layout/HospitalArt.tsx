export function HospitalArt() {
  return (
    <svg className="hospital-art" viewBox="0 0 540 218" aria-hidden="true">
      <defs>
        <pattern id="windows" width="24" height="29" patternUnits="userSpaceOnUse">
          <rect x="3" y="5" width="14" height="16" rx="2" fill="#66b4bd" />
          <path d="M4 6h12v5H4" fill="#97d4d6" />
        </pattern>
        <g id="tree">
          <path d="M0 0v-44" stroke="#177477" strokeWidth="4" />
          <path d="M0-9C-30-10-13-71 0-71S30-10 0-9" fill="currentColor" />
          <path stroke="#137a77" d="M0-5v-45m0 23 8-10m-8 1-6-8" fill="none" strokeWidth="2" />
        </g>
      </defs>
      <circle cx="397" cy="68" r="42" fill="#ffdb90" />
      <path fill="#afe3d9" d="M0 196Q82 110 158 133T355 100Q460 46 540 96V218H0" />
      <path
        d="M42 173v-38h23v-19h31v53h11V91h21V79h14v12h13v86h260v-70h26v-10h13v10h10v32h16V83h32v73h28v62H42"
        fill="#89d0c9"
      />
      <g fill="#fff" opacity=".85">
        <path d="M87 68q2-10 14-9 12-31 34-6 22-5 24 15zM442 54q6-13 17-11 10-21 26-3 19-4 21 14z" />
      </g>
      <g stroke="#278e91" strokeWidth="2" fill="none" strokeLinecap="round">
        <path d="M169 36q7-1 11 5 3-7 10-8m-2 17q4 0 8 4 3-6 8-6m229 27q7-1 10 4 4-6 10-7" />
      </g>
      <path fill="#59b7ad" d="M0 193Q80 154 147 173T342 161Q468 142 540 176V218H0" />
      <rect x="140" y="99" width="302" height="102" fill="#eafaf7" />
      <path fill="#319394" d="M135 94h312v9H135z" />
      <path fill="url(#windows)" d="M146 113h285v83H146z" />
      <path fill="#9ad6d4" d="M338 54h26v147h-26zM442 102h12v96h-12z" />
      <path fill="#fff" d="M220 49h127v152H220z" />
      <path fill="#26898f" d="M214 45h146v8H214z" />
      <path d="M277 62h13v12h12v13h-12v12h-13V87h-12V74h12z" fill="#0ca892" />
      <path fill="url(#windows)" d="M239 114h94v28h-94z" />
      <path fill="#bee7e3" d="M242 162h81v39h-81z" />
      <path fill="#27677a" d="M259 163h48v38h-48z" />
      <path stroke="#d0eeeb" d="M283 163v38" strokeWidth="3" />
      <path fill="#189f95" d="M229 152h108l11 13H218z" />
      <path fill="#176776" d="M218 165h130v5H218z" />
      <path fill="#a6d8d9" d="M230 196h106v6H230zM219 202h128v6H219z" />
      {[65, 114, 176, 392, 449, 500].map((x, i) => (
        <use
          key={x}
          href="#tree"
          transform={`translate(${x} 204) scale(${[0.89, 1.22, 0.7, 0.82, 1.1, 1.45][i]})`}
          color={i % 2 ? "#218d84" : "#36b397"}
        />
      ))}
      <path fill="#298c84" d="M0 202q37-22 62-4 28-25 53 1 42-22 85 6h166q27-26 55-6 60-30 119-2v21H0z" />
      <g transform="translate(90 165)">
        <path fill="#fff" d="M0 40V6q0-6 7-6h58l6 8h14l15 17v15z" />
        <path fill="#245b74" d="M71 12h12l10 12H71z" />
        <path d="M0 30h100v5H0zM25 5h7v7h7v7h-7v7h-7v-7h-7v-7h7z" fill="#f07066" />
        <rect x="56" y="-5" width="10" height="5" rx="2" fill="#ed725c" />
        {[19, 81].map((x) => (
          <circle key={x} cx={x} cy="40" r="7" stroke="#1e4958" strokeWidth="5" fill="#b6dada" />
        ))}
      </g>
    </svg>
  );
}
