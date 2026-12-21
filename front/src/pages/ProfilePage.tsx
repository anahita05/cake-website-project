import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { Link } from "react-router-dom";
import AuthCard from "../components/login-register/AuthCard";
import InputField from "../components/login-register/InputField";
import { FiUser } from "react-icons/fi";
import { useAuthStore } from "../store/authStore";
import { updateProfile } from "../service/auth.service";

const schema = z.object({
  first_name: z.string().max(150, "Too long").optional(),
  last_name: z.string().max(150, "Too long").optional(),
  phone_number: z.string().max(20, "Too long").optional(),
});

type FormValues = z.infer<typeof schema>;

export default function ProfilePage() {
  const user = useAuthStore((s) => s.user);
  const setUser = useAuthStore((s) => s.setUser);
  const [serverError, setServerError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [isLoading, setIsLoading] = useState(false);

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      first_name: user?.first_name ?? "",
      last_name: user?.last_name ?? "",
      phone_number: user?.phone_number ?? "",
    },
  });

  useEffect(() => {
    reset({
      first_name: user?.first_name ?? "",
      last_name: user?.last_name ?? "",
      phone_number: user?.phone_number ?? "",
    });
  }, [user, reset]);

  const onSubmit = async (data: FormValues) => {
    setIsLoading(true);
    setServerError(null);
    setSaved(false);
    try {
      const updated = await updateProfile({
        first_name: data.first_name ?? "",
        last_name: data.last_name ?? "",
        phone_number: data.phone_number || null,
      });
      setUser(updated);
      setSaved(true);
    } catch (err) {
      setServerError(
        err instanceof Error ? err.message : "Could not update profile.",
      );
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <AuthCard
      title="Your profile"
      subtitle="Update your personal details"
      panelProps={{
        icon: <FiUser className="w-7 h-7 text-white" />,
        title: (
          <>
            Manage your
            <br />
            account
          </>
        ),
        subtitle: "Keep your details up to date for a smoother checkout.",
        features: [
          "Edit your name and phone",
          "Email is managed by sign-in",
          "Set a password for email login",
        ],
      }}
    >
      <form
        onSubmit={handleSubmit(onSubmit)}
        noValidate
        className="flex flex-col gap-3.5"
      >
        {serverError && (
          <div
            role="alert"
            className="bg-red-50 border border-red-200 text-red-700 text-xs rounded-xl px-4 py-3"
          >
            {serverError}
          </div>
        )}
        {saved && (
          <div className="bg-green-50 border border-green-200 text-green-800 text-xs rounded-xl px-4 py-3">
            Profile updated.
          </div>
        )}

        <div className="text-xs text-neutral-500 bg-neutral-50 border border-neutral-100 rounded-xl px-4 py-3">
          <div>
            <span className="font-medium text-neutral-700">Email:</span>{" "}
            {user?.email ?? "-"}
          </div>
          <div>
            <span className="font-medium text-neutral-700">Username:</span>{" "}
            {user?.username ?? "-"}
          </div>
        </div>

        <InputField
          id="first_name"
          label="First name"
          type="text"
          placeholder="First name"
          error={errors.first_name?.message}
          {...register("first_name")}
        />
        <InputField
          id="last_name"
          label="Last name"
          type="text"
          placeholder="Last name"
          error={errors.last_name?.message}
          {...register("last_name")}
        />
        <InputField
          id="phone_number"
          label="Phone number"
          type="tel"
          placeholder="+98..."
          error={errors.phone_number?.message}
          {...register("phone_number")}
        />

        <button
          type="submit"
          disabled={isLoading}
          className="w-full h-10 rounded-xl text-sm font-semibold text-white bg-red-700 hover:bg-red-800 transition-all disabled:opacity-60 disabled:cursor-not-allowed flex items-center justify-center gap-2"
        >
          {isLoading ? (
            <>
              <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
              Saving...
            </>
          ) : (
            "Save changes"
          )}
        </button>

        <p className="text-center text-xs text-neutral-400">
          Need a password for email login?{" "}
          <Link
            to="/set-password"
            className="text-red-700 font-semibold hover:text-red-900"
          >
            Set password
          </Link>
        </p>
      </form>
    </AuthCard>
  );
}
