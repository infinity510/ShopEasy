// Crisp, offline-safe vector brand emblems for Indian e-commerce & quick-commerce stores.
const SITE_LOGO_SVGS = {
  flipkart: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#2874F0"/>
      <path d="M10.5 12h15l1.6 15.5a2 2 0 0 1-2 2.2H10.9a2 2 0 0 1-2-2.2L10.5 12z" fill="#FFE500"/>
      <path d="M13.5 12V9.8a4.5 4.5 0 0 1 9 0V12" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round"/>
      <path d="M19.8 15.5h-2c-.9 0-1.3.5-1.3 1.4v1.4h3l-.4 2.6h-2.6v6.2h-2.8v-6.2h-1.8v-2.6h1.8v-1.5c0-2.1 1.2-3.6 3.7-3.6.9 0 1.9.1 2.4.3v2z" fill="#2874F0"/>
    </svg>
  `,
  amazon_in: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#131921"/>
      <path d="M19.8 19.6c0 1.2.1 2.2-.7 3.1-.5.6-1.3.9-2.2.9-1.2 0-2-.7-2-1.8 0-1.8 1.6-2.3 4.9-2.3v.1zm2.8 4.4c-.2.2-.5.2-.7.1-.9-.7-1.1-1.1-1.6-1.8-1.5 1.5-2.6 2-4.6 2-2.3 0-4.2-1.4-4.2-4.3 0-2.2 1.2-3.8 3-4.6 1.5-.7 3.7-.8 5.3-.9v-.3c0-.7.1-1.6-.4-2.2-.4-.5-1.1-.7-1.7-.7-1.2 0-2.3.6-2.6 1.9-.1.3-.3.6-.6.6l-2.3-.3c-.2-.1-.5-.3-.4-.7.6-2.8 3.2-3.7 5.5-3.7 1.2 0 2.8.3 3.7 1.2 1.2 1.1 1.1 2.5 1.1 4.1v3.7c0 1.1.5 1.6.9 2.2.2.2.2.5 0 .7l-1.5 1.4z" fill="#FFFFFF"/>
      <path d="M7.5 25.8c4.6 3.3 11.4 4.1 17.6 1.8" fill="none" stroke="#FF9900" stroke-width="2.4" stroke-linecap="round"/>
      <path d="M23.5 25.7l3.3-.4-.7 3.2" fill="none" stroke="#FF9900" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>
  `,
  zepto: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#3C006B"/>
      <path d="M0 18L36 0v36H0z" fill="#5E17EB" opacity="0.45"/>
      <path d="M10 11.5h15.5l-9.2 10.5H26" fill="none" stroke="#FF3269" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M11 11.5h13.5l-9 10.5H25" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="26.5" cy="11.5" r="2.2" fill="#00E5FF"/>
    </svg>
  `,
  blinkit: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#F8CB46"/>
      <path d="M19.8 6.5L11.2 19.5h6.1l-1.5 10L25 16h-6.2l1-9.5z" fill="#1C1C1C"/>
      <circle cx="25.5" cy="25.5" r="4" fill="#0C831F"/>
      <path d="M25.5 23.8v3.4M23.8 25.5h3.4" stroke="#FFFFFF" stroke-width="1.5" stroke-linecap="round"/>
    </svg>
  `,
  swiggy_instamart: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#FC8019"/>
      <path d="M18 6.8c-4.9 0-8.6 3.7-8.6 8.6 0 6.1 8.6 13.8 8.6 13.8s8.6-7.7 8.6-13.8c0-4.9-3.7-8.6-8.6-8.6z" fill="#FFFFFF"/>
      <path d="M13.2 14.5h9.6l-1.1 5.2a1.5 1.5 0 0 1-1.5 1.2h-4.4a1.5 1.5 0 0 1-1.5-1.2l-1.1-5.2z" fill="#FC8019"/>
      <path d="M15.4 14.5l1.6-2.8M20.6 14.5L19 11.7" stroke="#FC8019" stroke-width="1.8" stroke-linecap="round"/>
    </svg>
  `,
  bigbasket: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#FFFFFF"/>
      <path d="M9 15.5h18l-2 11a2 2 0 0 1-2 1.6H13a2 2 0 0 1-2-1.6l-2-11z" fill="#84C225"/>
      <path d="M9 15.5h9v12.6h-5a2 2 0 0 1-2-1.6l-2-11z" fill="#E41B23"/>
      <path d="M12.5 15.5l4-6.2M23.5 15.5l-4-6.2" stroke="#1E293B" stroke-width="2.4" stroke-linecap="round"/>
      <path d="M7.5 15.5h21" stroke="#1E293B" stroke-width="2.2" stroke-linecap="round"/>
    </svg>
  `,
  croma: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#121212"/>
      <path d="M23.5 12.2a7.4 7.4 0 1 0 0 11.6" fill="none" stroke="#00E9BF" stroke-width="3.6" stroke-linecap="round"/>
      <circle cx="24.5" cy="18" r="2.3" fill="#FFFFFF"/>
      <path d="M11 8.2h14" stroke="#00E9BF" stroke-width="2" stroke-linecap="round" opacity="0.65"/>
    </svg>
  `,
  reliance_digital: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#E42529"/>
      <circle cx="18" cy="18" r="10.2" fill="none" stroke="#FFFFFF" stroke-width="2.4" opacity="0.92"/>
      <path d="M13.5 23.5v-11h5.2a3.3 3.3 0 0 1 0 6.6h-5.2M18.4 19.1l4.4 4.4" fill="none" stroke="#FFFFFF" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>
  `,
  vijay_sales: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#C62828"/>
      <path d="M9 10.5l6.8 15h4.4l6.8-15h-4l-5 11.2-5-11.2H9z" fill="#FFFFFF"/>
      <path d="M16 10.5h4l-2 4.5-2-4.5z" fill="#FCD34D"/>
    </svg>
  `,
  tata_cliq: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#8D1B54"/>
      <circle cx="17.2" cy="17.2" r="7.5" fill="none" stroke="#FFFFFF" stroke-width="3"/>
      <path d="M22.5 22.5l5 5" stroke="#FF4081" stroke-width="3.6" stroke-linecap="round"/>
      <circle cx="17.2" cy="17.2" r="2.2" fill="#FF80AB"/>
    </svg>
  `,
  jiomart: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#0078AD"/>
      <circle cx="18" cy="18" r="11" fill="#E31837"/>
      <path d="M11.5 14h2.6l1.7 7.8h8.2l1.6-5.6H15" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="16.4" cy="24.6" r="1.4" fill="#FFFFFF"/>
      <circle cx="22.8" cy="24.6" r="1.4" fill="#FFFFFF"/>
    </svg>
  `,
  meesho: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#570D48"/>
      <path d="M8.5 24.5V15a3.8 3.8 0 0 1 7.6 0v9.5M16.1 17.5a3.8 3.8 0 0 1 7.6 0v7M23.7 19.2v-2.2a3.8 3.8 0 0 1 3.8-3.8" fill="none" stroke="#F43397" stroke-width="3.3" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="27.5" cy="13.2" r="2.2" fill="#FDE047"/>
    </svg>
  `,
  snapdeal: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#E40046"/>
      <path d="M10.5 12l15 5-6.8 3.2-3.2 6.8-5-15z" fill="#FFFFFF"/>
      <path d="M17.2 18.8l8.3 6.2" stroke="#FFD6E0" stroke-width="2.4" stroke-linecap="round"/>
    </svg>
  `,
  myntra: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#FFFFFF"/>
      <path d="M7.5 25.5L13 11l4.8 9.2" fill="none" stroke="#F13AB1" stroke-width="4.2" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M13 11l5 10.5L23 11" fill="none" stroke="#FD913C" stroke-width="4.2" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M18 21.5L23 11l5.5 14.5" fill="none" stroke="#E72744" stroke-width="4.2" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>
  `,
  ajio: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#2C4152"/>
      <path d="M10 26L18 9l8 17" fill="none" stroke="#FFFFFF" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M13 21.2h10" stroke="#D4AF37" stroke-width="2.4" stroke-linecap="round"/>
    </svg>
  `,
  nykaa: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#FC2779"/>
      <path d="M11 25.5v-15l11 15v-15" fill="none" stroke="#FFFFFF" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M26 9.5l1 2.2 2.2 1-2.2 1-1 2.2-1-2.2-2.2-1 2.2-1 1-2.2z" fill="#FFFFFF"/>
    </svg>
  `,
  milkbasket: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#00A651"/>
      <path d="M10.5 14h15l-1.5 13h-12l-1.5-13z" fill="#FFFFFF"/>
      <path d="M14 14v-2.2a4 4 0 0 1 8 0V14" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round"/>
      <path d="M18 17.2c1.8 2.2 2.8 3.6 2.8 5a2.8 2.8 0 0 1-5.6 0c0-1.4 1-2.8 2.8-5z" fill="#00A651"/>
    </svg>
  `,
  dmart_ready: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#1B7F3A"/>
      <rect x="7" y="9" width="22" height="18" rx="4" fill="#FFFFFF"/>
      <path d="M12 22.5v-9h4.6a4.5 4.5 0 0 1 0 9H12z" fill="none" stroke="#1B7F3A" stroke-width="2.6" stroke-linejoin="round"/>
      <circle cx="23.5" cy="18" r="2.2" fill="#E31837"/>
    </svg>
  `,
  country_delight: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#15803D"/>
      <path d="M18 8c3.6 4.8 6.4 8.6 6.4 12.2a6.4 6.4 0 1 1-12.8 0C11.6 16.6 14.4 12.8 18 8z" fill="#FFFFFF"/>
      <circle cx="16.4" cy="21" r="1.6" fill="#FDE047"/>
    </svg>
  `,
  purplle: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#6D28D9"/>
      <path d="M12.5 26.5v-16h6.4a4.8 4.8 0 0 1 0 9.6h-6.4" fill="none" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="25" cy="11.5" r="2.1" fill="#F472B6"/>
    </svg>
  `,
  firstcry: `
    <svg viewBox="0 0 36 36" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="8" fill="#FF6B00"/>
      <circle cx="18" cy="18" r="10.2" fill="#FFFFFF"/>
      <path d="M14.5 22v-8h7M14.5 17.8h5.2" fill="none" stroke="#FF6B00" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="23.5" cy="22" r="2" fill="#00A651"/>
    </svg>
  `,
};

export function getSiteLogoSvg(siteId) {
  return SITE_LOGO_SVGS[siteId] || "";
}
