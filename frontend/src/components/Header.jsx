import React from "react";
import { Link } from "react-router-dom";

const Header = () => {
   return (
      <header className="w-full px-6 py-4 backdrop-blur-sm bg-white border-b border-gray-200/50">
         <div className="mx-auto flex max-w-7xl items-center justify-between">
            <Link
               to="/bacias"
               className="flex items-center gap-1"
               aria-label="OrBee — página de bacias"
            >
               <svg
                  xmlns="http://www.w3.org/2000/svg"
                  width="30"
                  height="30"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  className="lucide lucide-bee-icon lucide-bee"
               >
                  <path d="m8 2 1.88 1.88" stroke="#2f4538" />
                  <path d="M14.12 3.88 16 2" stroke="#2f4538" />
                  <path d="M9 7V6a3 3 0 1 1 6 0v1" stroke="#2f4538" />
                  <path
                     d="M5 7a3 3 0 1 0 2.2 5.1C9.1 10 12 7 12 7s2.9 3 4.8 5.1A3 3 0 1 0 19 7Z"
                     stroke="#2f4538"
                  />
                  <path d="M7.56 12h8.87" stroke="#2f4538" />
                  <path d="M7.5 17h9" stroke="#2f4538" />
                  <path
                     d="M15.5 10.7c.9.9 1.4 2.1 1.5 3.3 0 5.8-5 8-5 8s-5-2.2-5-8c.1-1.2.6-2.4 1.5-3.3"
                     stroke="#2f4538"
                  />
               </svg>
               <span
                  className="text-2xl font-medium text-[#2f4538]"
                  style={{
                     fontFamily: '"Fraunces", serif',
                  }}
               >
                  orbee
               </span>{" "}
            </Link>
         </div>
      </header>
   );
};

export default Header;
