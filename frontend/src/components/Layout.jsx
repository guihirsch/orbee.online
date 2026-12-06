const Layout = ({ children }) => {
   return (
      <div
         data-theme="orbee"
         className="min-h-screen bg-gradient-to-br from-[#D9ED92] via-[#B5E48C] to-[#99D98C]"
      >
         {/* Main content */}
         <main className="mx-auto max-w-none flex-1">{children}</main>
      </div>
   );
};

export default Layout;
