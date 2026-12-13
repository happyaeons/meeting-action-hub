/** Original ink illustration for the import surface. */
export function Artwork() {
  return (
    <svg className="artwork" viewBox="0 0 460 212" fill="none" aria-hidden="true">
      <g strokeLinecap="round" strokeLinejoin="round">
        <g stroke="#b4a9e5" strokeWidth="3.8">
          {[5, 12, 6, 22, 36, 21, 50, 78, 46, 16, 39, 31, 13, 6, 12, 5].map((h, i) => (
            <path
              key={i}
              opacity={0.45 + i * 0.03}
              d={'M' + (13 + i * 7.4) + ' ' + (123 - h / 2) + 'v' + h}
            />
          ))}
        </g>
        <path
          d="M50 74C47 26 138 23 129 45C121 64 89 37 122 21C159 3 202 26 227 46"
          stroke="#787671"
          strokeWidth="1.6"
          strokeDasharray="5 6"
        />
        <path d="M216 47l13 1-4-13" stroke="#787671" strokeWidth="1.8" />
        <path
          d="M330 157c34 18 58 8 75-9 16-17-3-25-11-12-12 20 9 38 55 20"
          stroke="#787671"
          strokeWidth="1.7"
          strokeDasharray="4 6"
        />
        <ellipse cx="231" cy="187" rx="122" ry="7" fill="#e5e3df" opacity=".68" />
        <g stroke="var(--navy)" strokeWidth="2.5">
          <g transform="rotate(11 282 114)">
            <path d="M226 44Q226 37 233 37h89l24 24v112q0 8-8 8H231q-7 0-7-7Z" fill="var(--navy)" />
            <path d="M219 38q0-7 8-7h88l25 24v113q0 7-8 7H226q-7 0-7-7Z" fill="#fffefa" />
            <path d="M314 31l1 18q0 7 7 7l18-1" fill="var(--sky)" />
            <path d="M240 53h40" strokeWidth="5" />
            <path d="M240 61h58" strokeWidth="2" />
            {[0, 1, 2].map((n) => (
              <g key={n} transform={'translate(239 ' + (77 + n * 29) + ')'}>
                <rect
                  width="16"
                  height="16"
                  rx="3"
                  fill={n === 0 ? '#ffcd87' : n === 1 ? 'var(--mint)' : '#fffefa'}
                  strokeWidth="2.1"
                />
                {n < 2 && <path d="M4 6l5 5L20-3" strokeWidth="3" />}
                <path
                  d={'M27 3h' + (n === 1 ? 43 : 54) + ' M27 12h' + (n === 0 ? 39 : 51)}
                  strokeWidth="2.4"
                />
              </g>
            ))}
          </g>
          <g transform="rotate(-13 168 109)">
            <path d="M156 143h17v30h-17z" fill="#a493e9" />
            <path d="M122 179c1-13 15-14 36-14h14q33 0 35 14v4h-85z" fill="var(--navy)" />
            <path d="M121 179c2-13 15-15 37-15h10c22 0 33 4 34 15Z" fill="#c8baef" />
            <rect x="128" y="31" width="70" height="104" rx="35" fill="#a294f1" />
            <path d="M137 100V65q0-26 28-27" stroke="var(--lavender)" strokeWidth="4.5" />
            <path d="M128 71h11m-11 10h11m-11 10h11m48-20h11m-11 10h11m-11 10h11" strokeWidth="3" />
            <path
              d="M187 47q6 6 6 22v32q-3 26-30 30h9q27-6 26-35V66q0-11-11-19"
              fill="var(--primary)"
              stroke="none"
            />
            {[0, 1, 2, 3, 4].map((n) => (
              <path strokeWidth="3.1" key={n} d={'M151 ' + (55 + n * 10) + 'h24'} />
            ))}
            <circle cx="163" cy="113" r="6" fill="#fffefa" />
            <path
              d="M107 92q0-5 5-5t5 5v10a46 46 0 0 0 92 0V91q0-5 5-5t5 5v11a56 56 0 0 1-112 0z"
              fill="#fffefa"
            />
            <path d="M117 147l10 3m-6 3 7 2M144 173h24" strokeWidth="1.6" />
          </g>
          <g transform="translate(352 107) rotate(12)">
            <path
              d="M-18 26C-35 25-41 12-40 1c1-15 14-29 37-29 29 0 42 13 42 29 0 17-11 27-38 28l-17 12Z"
              fill="var(--navy)"
            />
            <path
              d="M-21 22C-38 21-44 8-43-3c1-15 14-29 37-29 29 0 42 13 42 29 0 17-11 27-38 28l-17 12Z"
              fill="#ffcd87"
            />
            <path d="M-20-3l11 11L12-14" strokeWidth="5" />
          </g>
          <path
            d="M365 24q0 17-15 20 14 1 15 18 3-16 16-18-14-4-16-20ZM89 146q0 13-12 15 11 1 12 14 3-12 13-14-12-3-13-15Z"
            fill="#ffd589"
            strokeWidth="2"
          />
          <path d="M204 11q0 11-9 12 9 1 9 12 2-10 10-12-8-2-10-12" fill="#fffefa" strokeWidth="1.8" />
          <path d="M393 79l11-10m-6 21 16-2m-11 13 9 3M103 76l-9-6m16-3-3-7" strokeWidth="2.4" />
        </g>
      </g>
    </svg>
  )
}
